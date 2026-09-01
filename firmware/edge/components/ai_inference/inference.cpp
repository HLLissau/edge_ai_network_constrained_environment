#include "esp_log.h"
#include "models.h"

// Include TFLM
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/micro/micro_interpreter.h"

// Tensor arena size, found by trial and error
#define TENSOR_ARENA_SIZE (200 * 512)
// Static variables
static const tflite::Model *model = nullptr;
static tflite::MicroInterpreter *interpreter = nullptr;
alignas(16) static uint8_t tensor_arena[TENSOR_ARENA_SIZE];
static TfLiteTensor *input = nullptr;
static TfLiteTensor *output = nullptr;
static const char *TAG_INF = "Inference";

/**
 * @brief Initialize the TFLite Micro interpreter with the model.
 *
 * @return True if initialization was successful, false otherwise.
 */
bool inference_init()
{
    if (interpreter)
    {
        return true;
    }

    // Load TFlite model
    model = tflite::GetModel(MODEL_NAME);
    if (model->version() != TFLITE_SCHEMA_VERSION)
    {
        ESP_LOGE(TAG_INF, "Model schema mismatch!");
        return false;
    }

    // Create an interpreter
    static tflite::MicroMutableOpResolver<12> micro_op_resolver;
    // Conv1D
    micro_op_resolver.AddReshape();
    micro_op_resolver.AddConv2D();
    // MaxPool1D
    micro_op_resolver.AddMaxPool2D();
    // Flatten
    micro_op_resolver.AddShape();
    micro_op_resolver.AddExpandDims();
    micro_op_resolver.AddStridedSlice();
    micro_op_resolver.AddPack();
    // Dense with sigmoid activation
    micro_op_resolver.AddFullyConnected();
    micro_op_resolver.AddSoftmax();

    micro_op_resolver.AddLogistic();
    static tflite::MicroInterpreter static_interpreter(model, micro_op_resolver, tensor_arena, TENSOR_ARENA_SIZE);
    interpreter = &static_interpreter;

    // Allocate memory for input and output tensors
    if (interpreter->AllocateTensors() != kTfLiteOk)
    {
        ESP_LOGE(TAG_INF, "Failed to allocate tensors!");
        return false;
    }

    // Get pointers for input and output tensors
    input = interpreter->input(0);
    output = interpreter->output(0);

    if (!input || !output || input->type != kTfLiteInt8 ||
        output->type != kTfLiteInt8 ||
        input->bytes != IMAGE_WIDTH * IMAGE_HEIGHT * IMAGE_CHANNELS ||
        output->bytes < static_cast<int>(sizeof(int8_t)))
    {
        ESP_LOGE(TAG_INF, "Unexpected model tensor configuration");
        interpreter = nullptr;
        input = nullptr;
        output = nullptr;
        return false;
    }

    // Print input and output tensor types and dimensions
    ESP_LOGI(TAG_INF, "Input tensor type: %s, shape: %d, %d, %d",
             TfLiteTypeGetName(input->type), input->dims->data[0], input->dims->data[1], input->dims->data[2]);
    ESP_LOGI(TAG_INF, "Output tensor type: %s, shape: %d, %d",
             TfLiteTypeGetName(output->type), output->dims->data[0], output->dims->data[1]);

    ESP_LOGI(TAG_INF, "Input dims: %d %d %d %d",
             input->dims->data[0],
             input->dims->data[1],
             input->dims->data[2],
             input->dims->data[3]);
    ESP_LOGI("INFER", "INPUT tensor info:");
    ESP_LOGI("INFER", "  type       : %d", input->type);
    ESP_LOGI("INFER", "  scale      : %f", input->params.scale);
    ESP_LOGI("INFER", "  zero_point : %d", input->params.zero_point);
    ESP_LOGI("INFER", "  bytes      : %d", input->bytes);
    return true;
}

/**
 * @brief Set the input tensor data directly (assuming already quantized).
 * @param data Pointer to the quantized input data (int8_t).
 */
bool inference_set_input(const int8_t *data)
{
    if (!input || !data || input->type != kTfLiteInt8)
    {
        return false;
    }

    memcpy(input->data.int8, data, input->bytes);
    return true;
}

bool inference_predict_binary(float *face_prob)
{
    if (!interpreter || !output || !face_prob || output->type != kTfLiteInt8 ||
        output->bytes < static_cast<int>(sizeof(int8_t)))
    {
        return false;
    }

    if (interpreter->Invoke() != kTfLiteOk)
        return false;

    int8_t raw = output->data.int8[0];

    *face_prob =
        (static_cast<float>(raw) - output->params.zero_point) * output->params.scale;

    return true;
}

bool inference_get_input_quantization(float *scale, int *zero_point)
{
    if (!input || !scale || !zero_point || input->params.scale <= 0.0f)
    {
        return false;
    }

    *scale = input->params.scale;
    *zero_point = input->params.zero_point;
    return true;
}

void inference_deinit(void)
{
    interpreter = nullptr;
    input = nullptr;
    output = nullptr;
    model = nullptr;
}