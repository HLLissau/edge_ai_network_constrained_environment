#include <cmath>
#include "esp_log.h"
#include "esp_heap_caps.h"
#include "image_preprocess.h"
#include "inference.h"
#include "models.h"
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/micro/micro_interpreter.h"

// The ImageWoof activation plan requires about 2.46 MiB.
#define TENSOR_ARENA_SIZE (3 * 1024 * 1024)

static const char *TAG = "Inference";
static tflite::MicroInterpreter *interpreter = nullptr;
static uint8_t *tensor_arena = nullptr;
static TfLiteTensor *input = nullptr;
static TfLiteTensor *output = nullptr;
static bool initialized = false;

bool inference_init()
{
    if (initialized)
    {
        return true;
    }
    const tflite::Model *model = tflite::GetModel(MODEL_NAME);
    if (model->version() != TFLITE_SCHEMA_VERSION)
    {
        ESP_LOGE(TAG, "Model schema mismatch");
        return false;
    }

    static tflite::MicroMutableOpResolver<9> resolver;
    static const TfLiteStatus registrations[] = {
        resolver.AddTranspose(),
        resolver.AddConv2D(),
        resolver.AddMaxPool2D(),
        resolver.AddDepthwiseConv2D(),
        resolver.AddDequantize(),
        resolver.AddSum(),
        resolver.AddMul(),
        resolver.AddQuantize(),
        resolver.AddFullyConnected(),
    };
    for (TfLiteStatus status : registrations)
    {
        if (status != kTfLiteOk)
        {
            ESP_LOGE(TAG, "Failed to register an ImageWoof operator");
            return false;
        }
    }

    if (tensor_arena == nullptr)
    {
        tensor_arena = static_cast<uint8_t *>(heap_caps_aligned_alloc(
            16, TENSOR_ARENA_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    }
    if (tensor_arena == nullptr)
    {
        ESP_LOGE(TAG, "Failed to allocate %u-byte tensor arena in PSRAM",
                 static_cast<unsigned>(TENSOR_ARENA_SIZE));
        return false;
    }

    static tflite::MicroInterpreter static_interpreter(model, resolver, tensor_arena,
                                                       TENSOR_ARENA_SIZE);
    interpreter = &static_interpreter;
    if (interpreter->AllocateTensors() != kTfLiteOk)
    {
        ESP_LOGE(TAG, "Failed to allocate ImageWoof tensors");
        return false;
    }
    input = interpreter->input(0);
    output = interpreter->output(0);
    if (input == nullptr || output == nullptr ||
        input->type != kTfLiteInt8 || input->dims->size != 4 ||
        input->dims->data[0] != 1 || input->dims->data[1] != IMAGE_CHANNELS ||
        input->dims->data[2] != IMAGE_HEIGHT || input->dims->data[3] != IMAGE_WIDTH ||
        input->bytes != IMAGE_CHANNELS * IMAGE_HEIGHT * IMAGE_WIDTH ||
        !std::isfinite(input->params.scale) || input->params.scale <= 0.0f ||
        output->type != kTfLiteInt8 || output->dims->size != 2 ||
        output->dims->data[0] != 1 || output->dims->data[1] != NUM_CLASSES ||
        output->bytes != NUM_CLASSES ||
        !std::isfinite(output->params.scale) || output->params.scale <= 0.0f)
    {
        ESP_LOGE(TAG, "ImageWoof tensor shape, type, or quantization is incompatible");
        return false;
    }
    initialized = true;
    ESP_LOGI(TAG, "ImageWoof ready: int8 [1,%d,%d,%d], %d classes, input scale %.9f",
             IMAGE_CHANNELS, IMAGE_HEIGHT, IMAGE_WIDTH, NUM_CLASSES, input->params.scale);
    return true;
}

bool inference_set_image(const uint8_t *frame_buffer)
{
    if (!initialized || frame_buffer == nullptr)
    {
        ESP_LOGE(TAG, "Cannot set image before initialization or with a null buffer");
        return false;
    }
    image_preprocess(frame_buffer, input->data.int8, input->params.scale,
                     input->params.zero_point);
    return true;
}

bool inference_predict(float *prediction)
{
    if (!initialized || prediction == nullptr)
    {
        ESP_LOGE(TAG, "Cannot predict before initialization or with a null output");
        return false;
    }
    if (interpreter->Invoke() != kTfLiteOk)
    {
        ESP_LOGE(TAG, "ImageWoof inference failed");
        return false;
    }

    // The model ends in fully connected logits, not a softmax.
    int8_t largest = output->data.int8[0];
    for (int i = 1; i < NUM_CLASSES; ++i)
    {
        if (output->data.int8[i] > largest)
        {
            largest = output->data.int8[i];
        }
    }
    float sum = 0.0f;
    for (int i = 0; i < NUM_CLASSES; ++i)
    {
        prediction[i] = std::exp((static_cast<int>(output->data.int8[i]) - largest) *
                                 output->params.scale);
        sum += prediction[i];
    }
    for (int i = 0; i < NUM_CLASSES; ++i)
    {
        prediction[i] /= sum;
    }
    return true;
}
