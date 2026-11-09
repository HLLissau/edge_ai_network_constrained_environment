#include "esp_log.h"
#include "esp_heap_caps.h"
#include "models.h"
#include <cmath>
#include <cstring>

// Include TFLM
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/micro/micro_interpreter.h"

// MobileNetV2-0.5 (int8) needs about 1.32 MB of arena (measured with the
// tflite-micro host runtime); 3 MB leaves room for larger backbones.
#define TENSOR_ARENA_SIZE (3 * 1024 * 1024)
// Static variables
static const tflite::Model *model = nullptr;
static tflite::MicroInterpreter *interpreter = nullptr;
static uint8_t *tensor_arena = nullptr;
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
    tensor_arena = static_cast<uint8_t *>(heap_caps_aligned_alloc(
        16, TENSOR_ARENA_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    if (tensor_arena == nullptr)
    {
        ESP_LOGE(TAG_INF, "Failed to allocate %u-byte tensor arena in PSRAM; largest free block: %u bytes",
                 static_cast<unsigned>(TENSOR_ARENA_SIZE),
                 static_cast<unsigned>(heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)));
        return false;
    }

    // Load TFlite model
    model = tflite::GetModel(MODEL_NAME);
    if (model->version() != TFLITE_SCHEMA_VERSION)
    {
        ESP_LOGE(TAG_INF, "Model schema mismatch!");
        return false;
    }

    // Create an interpreter. The ImageWoof CNN uses depthwise-separable convs,
    // BatchNorm (ADD/MUL), ReLU activations, and global average pooling, so
    // the resolver must include these builtin ops in addition to the final
    // classifier layers.
    static tflite::MicroMutableOpResolver<20> micro_op_resolver;
    micro_op_resolver.AddReshape();
    micro_op_resolver.AddConv2D();
    micro_op_resolver.AddDepthwiseConv2D();
    micro_op_resolver.AddMaxPool2D();
    micro_op_resolver.AddMean();
    micro_op_resolver.AddSum();
    micro_op_resolver.AddTranspose();
    micro_op_resolver.AddPad();
    micro_op_resolver.AddRelu();
    micro_op_resolver.AddShape();
    micro_op_resolver.AddExpandDims();
    micro_op_resolver.AddStridedSlice();
    micro_op_resolver.AddPack();
    micro_op_resolver.AddAdd();
    micro_op_resolver.AddMul();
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
    ESP_LOGI(TAG_INF, "Tensor arena used: %u of %u bytes",
             (unsigned)interpreter->arena_used_bytes(), (unsigned)TENSOR_ARENA_SIZE);
    return true;
}

/**
 *  @brief Quantize the feature matrix from float to int8 and push it into the interpreter.
 *  @param features Pointer to the input feature matrix in float format.
 *  @return Pointer to the output feature matrix in int8 format.
 */
int8_t *inference_put_features(const float *features)
{
    // Quantize the feature matrix from float to int8 into the interpreter's input tensor
    for (size_t i = 0; i < static_cast<size_t>(input->bytes); ++i)
    {
        float val_quant_float = roundf(features[i] / input->params.scale) + input->params.zero_point;
        if (val_quant_float > 127.0f)
        {
            val_quant_float = 127.0f;
        }
        else if (val_quant_float < -128.0f)
        {
            val_quant_float = -128.0f;
        }
        input->data.int8[i] = static_cast<int8_t>(val_quant_float);
    }

    // Return pointer to the quantized input matrix (used in test function)
    return input->data.int8;
}

/**
 * @brief Set the input tensor data directly (assuming already quantized).
 * @param data Pointer to the quantized input data (int8_t).
 */
void inference_set_input(const int8_t *data)
{
    // Copy the quantized data directly into the interpreter's input tensor
    memcpy(input->data.int8, data, input->bytes);
}

/**
 * @brief Run inference on the model, obtain the prediction and dequantize to float.
 * @param prediction Pointer to store the prediction result. Expected to be of size NUM_CLASSES.
 * @return True if inference was successful, false otherwise.
 */
bool inference_predict(float *prediction)
{

    // -------------------------
    // 1. Run inference
    // -------------------------
    TfLiteStatus status = interpreter->Invoke();

    if (status != kTfLiteOk)
    {
        ESP_LOGE("INFER", "Invoke FAILED with status: %d", status);
        return false;
    }

    // -------------------------
    // 2. Get output tensor
    // -------------------------
    TfLiteTensor *out = interpreter->output(0);

    if (!out)
    {
        ESP_LOGE("INFER", "Output tensor is NULL!");
        return false;
    }

    // -------------------------
    // 3. Log tensor metadata
    // -------------------------
    /*
    ESP_LOGI("INFER", "Output tensor info:");
    ESP_LOGI("INFER", "  type       : %d", out->type);
    ESP_LOGI("INFER", "  bytes      : %d", out->bytes);
    ESP_LOGI("INFER", "  scale      : %f", out->params.scale);
    ESP_LOGI("INFER", "  zero_point : %d", out->params.zero_point);
    ESP_LOGI("INFER", "  dims size  : %d", out->dims->size);
    */
    int num_elements = 1;

    for (int i = 0; i < out->dims->size; i++)
    {
        ESP_LOGD("INFER", "  dim[%d] = %d", i, out->dims->data[i]);
        num_elements *= out->dims->data[i];
    }

    ESP_LOGD("INFER", "Computed num_elements = %d", num_elements);
    ESP_LOGD("INFER", "NUM_CLASSES (code)    = %d", NUM_CLASSES);

    // -------------------------
    // 4. Safety clamp
    // -------------------------
    if (num_elements > NUM_CLASSES)
    {
        ESP_LOGW("INFER", "WARNING: output larger than NUM_CLASSES! Clamping.");
        num_elements = NUM_CLASSES;
    }

    // -------------------------
    // 5. Raw output dump (INT8)
    // -------------------------
    ESP_LOGD("INFER", "Raw INT8 output:");
    for (int i = 0; i < num_elements; i++)
    {
        int8_t raw = out->data.int8[i];
        ESP_LOGD("INFER", "  out[%d] = %d", i, raw);
    }

    // -------------------------
    // 6. Dequantize + store prediction
    // -------------------------
    ESP_LOGD("INFER", "Dequantized output:");

    for (int i = 0; i < num_elements; i++)
    {
        float val =
            (static_cast<float>(out->data.int8[i]) - out->params.zero_point) * out->params.scale;

        prediction[i] = val;

        ESP_LOGD("INFER", "  pred[%d] = %.6f", i, val);
    }

    // -------------------------
    // 7. Fill remaining classes (debug safety)
    // -------------------------
    for (int i = num_elements; i < NUM_CLASSES; i++)
    {
        prediction[i] = 0.0f;
    }

    ESP_LOGD("INFER", "================ INFERENCE END ================");

    return true;
}
bool inference_predict_binary(float *face_prob)
{
    if (interpreter->Invoke() != kTfLiteOk)
        return false;

    TfLiteTensor *out = interpreter->output(0);
    if (!out)
        return false;

    // ESP_LOGI("INFER", "RAW out = %d", out->data.int8[0]);
    // ESP_LOGI("INFER", "scale=%f zp=%d", out->params.scale, out->params.zero_point);
    int8_t raw = out->data.int8[0];

    *face_prob =
        (static_cast<float>(raw) - out->params.zero_point) * out->params.scale;

    return true;
}