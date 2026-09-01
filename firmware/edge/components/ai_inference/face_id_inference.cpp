#include "esp_log.h"
#include "esp_heap_caps.h"
#include "models.h"

// TFLite Micro
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/micro/micro_interpreter.h"

// --------------------------------------------------
// CONFIG
// --------------------------------------------------
#define FACE_ID_TENSOR_ARENA_SIZE (200 * 1024)

static const char *TAG_FACE_ID = "FACE_ID";

// --------------------------------------------------
// STATIC STATE
// --------------------------------------------------
static const tflite::Model *model = nullptr;
static tflite::MicroInterpreter *interpreter = nullptr;

static uint8_t *tensor_arena = nullptr;

static TfLiteTensor *input = nullptr;
static TfLiteTensor *output = nullptr;

// --------------------------------------------------
// INIT
// --------------------------------------------------
bool face_id_init()
{
    if (interpreter)
    {
        return true;
    }

    tensor_arena = (uint8_t *)heap_caps_aligned_alloc(
        16,
        FACE_ID_TENSOR_ARENA_SIZE,
        MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);

    if (!tensor_arena)
    {
        ESP_LOGE(TAG_FACE_ID, "Failed to allocate tensor arena");
        return false;
    }

    model = tflite::GetModel(MODEL_NAME2);
    if (model->version() != TFLITE_SCHEMA_VERSION)
    {
        ESP_LOGE(TAG_FACE_ID, "Model schema mismatch!");
        free(tensor_arena);
        tensor_arena = nullptr;
        return false;
    }

    static tflite::MicroMutableOpResolver<12> resolver;

    resolver.AddReshape();
    resolver.AddConv2D();
    resolver.AddMaxPool2D();
    resolver.AddShape();
    resolver.AddExpandDims();
    resolver.AddStridedSlice();
    resolver.AddPack();
    resolver.AddFullyConnected();
    resolver.AddSoftmax();
    resolver.AddLogistic();

    static tflite::MicroInterpreter static_interpreter(
        model,
        resolver,
        tensor_arena,
        FACE_ID_TENSOR_ARENA_SIZE);

    interpreter = &static_interpreter;

    if (interpreter->AllocateTensors() != kTfLiteOk)
    {
        ESP_LOGE(TAG_FACE_ID, "Tensor allocation failed!");
        interpreter = nullptr;
        free(tensor_arena);
        tensor_arena = nullptr;
        return false;
    }

    input = interpreter->input(0);
    output = interpreter->output(0);

    if (!input || !output || input->type != kTfLiteInt8 ||
        output->type != kTfLiteInt8 ||
        input->bytes != IMAGE_WIDTH2 * IMAGE_HEIGHT2 * IMAGE_CHANNELS2 ||
        output->bytes / sizeof(int8_t) != NUM_CLASSES2)
    {
        ESP_LOGE(TAG_FACE_ID, "Unexpected face ID tensor configuration");
        interpreter = nullptr;
        input = nullptr;
        output = nullptr;
        free(tensor_arena);
        tensor_arena = nullptr;
        return false;
    }

    ESP_LOGI(TAG_FACE_ID, "Face ID model initialized");
    ESP_LOGI(TAG_FACE_ID, "Input type: %d scale=%f zp=%d",
             input->type,
             input->params.scale,
             input->params.zero_point);

    return true;
}

// --------------------------------------------------
// INPUT (direct int8)
// --------------------------------------------------
bool face_id_set_input(const int8_t *data)
{
    if (!input || !data || input->type != kTfLiteInt8)
    {
        return false;
    }

    memcpy(input->data.int8, data, input->bytes);
    return true;
}

// --------------------------------------------------
// INFERENCE (full output)
// --------------------------------------------------
bool face_id_predict(float *prediction, size_t prediction_count)
{
    if (!interpreter || !output || !prediction ||
        output->type != kTfLiteInt8 ||
        prediction_count < output->bytes / sizeof(int8_t))
    {
        return false;
    }

    if (interpreter->Invoke() != kTfLiteOk)
    {
        ESP_LOGE(TAG_FACE_ID, "Invoke failed");
        return false;
    }

    int num_elements = output->bytes / sizeof(int8_t);

    ESP_LOGI(TAG_FACE_ID, "Raw output:");

    for (int i = 0; i < num_elements; i++)
    {
        int8_t raw = output->data.int8[i];
        float val =
            (static_cast<float>(raw) - output->params.zero_point) *
            output->params.scale;

        prediction[i] = val;

        ESP_LOGI(TAG_FACE_ID, "  [%d] raw=%d val=%.4f", i, raw, val);
    }

    return true;
}
const char *face_id_class_name(int class_index)
{
    switch (class_index)
    {
    case 0:
        return "Harald";
    case 1:
        return "Lucas";
    case 2:
        return "Søren";
    default:
        return "Unknown";
    }
}

bool face_id_get_input_quantization(float *scale, int *zero_point)
{
    if (!input || !scale || !zero_point || input->params.scale <= 0.0f)
    {
        return false;
    }

    *scale = input->params.scale;
    *zero_point = input->params.zero_point;
    return true;
}

void face_id_deinit(void)
{
    interpreter = nullptr;
    input = nullptr;
    output = nullptr;
    model = nullptr;
    free(tensor_arena);
    tensor_arena = nullptr;
}
