#include <cmath>
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "image_preprocess.h"
#include "inference.h"
#include "models.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"

static const char *TAG = "Inference";
static tflite::MicroInterpreter *interpreter = nullptr;
static TfLiteTensor *input = nullptr;
static TfLiteTensor *output = nullptr;
static bool initialized = false;

bool inference_init(size_t arena_bytes)
{
    if (initialized)
    {
        return true;
    }
    const tflite::Model *model = tflite::GetModel(models);
    if (model->version() != TFLITE_SCHEMA_VERSION)
    {
        ESP_LOGE(TAG, "Model schema mismatch");
        return false;
    }

    // Union of the operators used by the Experiment 3 models.
    static tflite::MicroMutableOpResolver<12> resolver;
    const TfLiteStatus registrations[] = {
        resolver.AddTranspose(),
        resolver.AddConv2D(),
        resolver.AddMaxPool2D(),
        resolver.AddDepthwiseConv2D(),
        resolver.AddSum(),
        resolver.AddReshape(),
        resolver.AddMul(),
        resolver.AddFullyConnected(),
        resolver.AddPad(),
        resolver.AddAdd(),
        resolver.AddQuantize(),
        resolver.AddDequantize(),
    };
    for (TfLiteStatus status : registrations)
    {
        if (status != kTfLiteOk)
        {
            ESP_LOGE(TAG, "Failed to register a model operator");
            return false;
        }
    }

    uint8_t *tensor_arena = static_cast<uint8_t *>(heap_caps_aligned_alloc(
        16, arena_bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    if (tensor_arena == nullptr)
    {
        ESP_LOGE(TAG, "Failed to allocate %u-byte tensor arena in PSRAM",
                 static_cast<unsigned>(arena_bytes));
        return false;
    }

    static tflite::MicroInterpreter static_interpreter(model, resolver, tensor_arena, arena_bytes);
    interpreter = &static_interpreter;
    if (interpreter->AllocateTensors() != kTfLiteOk)
    {
        ESP_LOGE(TAG, "Failed to allocate model tensors in a %u-byte arena",
                 static_cast<unsigned>(arena_bytes));
        return false;
    }
    input = interpreter->input(0);
    output = interpreter->output(0);
    if (input == nullptr || output == nullptr ||
        input->type != kTfLiteInt8 || input->dims->size != 4 ||
        input->dims->data[0] != 1 || input->dims->data[1] != IMAGE_CHANNELS ||
        input->dims->data[2] != USB_INFER_FRAME_HEIGHT || input->dims->data[3] != USB_INFER_FRAME_WIDTH ||
        input->bytes != IMAGE_CHANNELS * USB_INFER_FRAME_HEIGHT * USB_INFER_FRAME_WIDTH ||
        !std::isfinite(input->params.scale) || input->params.scale <= 0.0f ||
        output->type != kTfLiteInt8 || output->dims->size != 2 ||
        output->dims->data[0] != 1 || output->dims->data[1] != USB_INFER_NUM_CLASSES ||
        output->bytes != USB_INFER_NUM_CLASSES ||
        !std::isfinite(output->params.scale) || output->params.scale <= 0.0f)
    {
        ESP_LOGE(TAG, "Model tensor shape, type, or quantization is incompatible");
        return false;
    }
    initialized = true;
    ESP_LOGI(TAG, "Model ready: int8 [1,%d,%d,%d] -> %d classes, input scale %.9f, zero point %d",
             IMAGE_CHANNELS, USB_INFER_FRAME_HEIGHT, USB_INFER_FRAME_WIDTH, USB_INFER_NUM_CLASSES,
             input->params.scale, static_cast<int>(input->params.zero_point));
    ESP_LOGI(TAG, "Tensor arena used: %u of %u bytes",
             static_cast<unsigned>(inference_arena_used()), static_cast<unsigned>(arena_bytes));
    return true;
}

size_t inference_arena_used(void)
{
    return initialized ? interpreter->arena_used_bytes() : 0;
}

bool inference_run(const uint8_t *frame, usb_infer_result_t *result)
{
    if (!initialized || frame == nullptr || result == nullptr)
    {
        ESP_LOGE(TAG, "Cannot run before initialization or with a null buffer");
        return false;
    }

    const int64_t start_us = esp_timer_get_time();
    image_preprocess(frame, input->data.int8, input->params.scale, input->params.zero_point);
    const int64_t preprocessed_us = esp_timer_get_time();
    if (interpreter->Invoke() != kTfLiteOk)
    {
        ESP_LOGE(TAG, "Model invocation failed");
        return false;
    }
    const int64_t invoked_us = esp_timer_get_time();

    // The model ends in fully connected logits, not a softmax.
    int largest_index = 0;
    for (int i = 1; i < USB_INFER_NUM_CLASSES; ++i)
    {
        if (output->data.int8[i] > output->data.int8[largest_index])
        {
            largest_index = i;
        }
    }
    const int largest = output->data.int8[largest_index];
    float sum = 0.0f;
    for (int i = 0; i < USB_INFER_NUM_CLASSES; ++i)
    {
        result->scores[i] = std::exp((static_cast<int>(output->data.int8[i]) - largest) *
                                     output->params.scale);
        sum += result->scores[i];
    }
    for (int i = 0; i < USB_INFER_NUM_CLASSES; ++i)
    {
        result->scores[i] /= sum;
    }
    result->top_class = static_cast<uint8_t>(largest_index);
    result->preprocess_us = static_cast<uint32_t>(preprocessed_us - start_us);
    result->invoke_us = static_cast<uint32_t>(invoked_us - preprocessed_us);
    return true;
}
