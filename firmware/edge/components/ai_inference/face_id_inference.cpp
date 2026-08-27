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
        return false;
    }

    input = interpreter->input(0);
    output = interpreter->output(0);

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
void face_id_set_input(const int8_t *data)
{
    memcpy(input->data.int8, data, input->bytes);
}

// --------------------------------------------------
// INFERENCE (full output)
// --------------------------------------------------
bool face_id_predict(float *prediction)
{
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
void evaluate_face_id(float *face_id_score, char *id_msg)
{
    int best_class = 0;
    float best_score = face_id_score[0];

    for (int i = 1; i < NUM_CLASSES2; i++)
    {
        if (face_id_score[i] > best_score)
        {
            best_score = face_id_score[i];
            best_class = i;
        }
    }

    switch (best_class)
    {
    case 0:
        snprintf(id_msg, 128, "Face ID: Harald (confidence: %.2f)", best_score);
        break;
    case 1:
        snprintf(id_msg, 128, "Face ID: Lucas (confidence: %.2f)", best_score);
        break;
    case 2:
        snprintf(id_msg, 128, "Face ID: Søren (confidence: %.2f)", best_score);
        break;
    default:
        snprintf(id_msg, 128, "Face ID: Unknown (confidence: %.2f)", best_score);
        break;
    }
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
