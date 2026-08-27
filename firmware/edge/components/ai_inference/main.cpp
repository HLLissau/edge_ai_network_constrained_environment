#include <cstdio>
#include <cstdint>
#include <cstring>
#include <chrono> // For timing
#include "nvs_flash.h"
#include "driver/usb_serial_jtag.h"
#include "esp_log.h"
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/portmacro.h"

// Project includes
#include "camera.h"
#include "image_preprocess.h"
#include "inference.h"
#include "models.h"
#include "face_id_inference.h"

// 0 = off, 1 = raw frame, 2 = RGB888, 3 = resized RGB, 4 = resized ID RGB
#define DEBUG_MODE 99

// --------------------------------------------------
// CONFIG
// --------------------------------------------------
static const char *TAG = "APP";
static const char *FRAME_PREAMBLE = "\n===FRAME===\n";
static constexpr size_t CHUNK_SIZE = 256;

// --------------------------------------------------
// IMAGE DIMENSIONS
// --------------------------------------------------
#define FRAME_SIZE (FRAME_W * FRAME_H * 2)
#define IMAGE_SIZE (IMAGE_WIDTH * IMAGE_HEIGHT)
#define IMAGE_SIZE2 (IMAGE_WIDTH2 * IMAGE_HEIGHT2)
#define RGB_SIZE (FRAME_W * FRAME_H * 3)
#define INPUT_SIZE (IMAGE_SIZE * 3)
#define INPUT_SIZE2 (IMAGE_SIZE2 * 3)

// --------------------------------------------------
// BUFFERS (PSRAM)
// --------------------------------------------------
// Camera frame (RGB565 raw from sensor)
static uint8_t *frame_buffer = nullptr;

// Intermediate RGB888 buffer (full frame)
static uint8_t *rgb_buffer = nullptr;

// Resized WIDTHxHEIGHT RGB buffer
static uint8_t *resized_buffer = nullptr;
// Resized ID_WIDTHxID_HEIGHT RGB buffer
static uint8_t *resized_id_buffer = nullptr;

// Final INT8 tensor input to model
static int8_t *input_tensor_test = nullptr;
static int8_t *input_tensor_id = nullptr;

// USB streaming buffer
static uint8_t usb_buffer[CHUNK_SIZE];

// Model output
static float output[NUM_CLASSES];

// --------------------------------------------------
// USB SEND
// --------------------------------------------------
void send_frame(uint8_t *buffer, size_t frame_size)
{
    usb_serial_jtag_write_bytes(FRAME_PREAMBLE,
                                strlen(FRAME_PREAMBLE),
                                pdMS_TO_TICKS(1000));

    for (size_t offset = 0; offset < frame_size;)
    {
        size_t to_write = (offset + CHUNK_SIZE < frame_size)
                              ? CHUNK_SIZE
                              : (frame_size - offset);

        memcpy(usb_buffer, buffer + offset, to_write);

        int written = usb_serial_jtag_write_bytes(
            usb_buffer,
            to_write,
            pdMS_TO_TICKS(1000));

        if (written > 0)
            offset += written;
        else
            vTaskDelay(1);
    }
}

// --------------------------------------------------
// SETUP
// --------------------------------------------------
void setup()
{
    ESP_ERROR_CHECK(nvs_flash_init());
    esp_log_level_set("*", ESP_LOG_INFO);

    // ---------------- PSRAM ALLOCATION ----------------

    rgb_buffer = (uint8_t *)heap_caps_malloc(RGB_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!rgb_buffer)
        abort();
    resized_buffer = (uint8_t *)heap_caps_malloc(IMAGE_SIZE * 3, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!resized_buffer)
        abort();
    resized_id_buffer = (uint8_t *)heap_caps_malloc(IMAGE_WIDTH2 * IMAGE_HEIGHT2 * 3, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!resized_id_buffer)
        abort();
    input_tensor_test = (int8_t *)heap_caps_malloc(INPUT_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!input_tensor_test)
        abort();
    input_tensor_id = (int8_t *)heap_caps_malloc(INPUT_SIZE2, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!input_tensor_id)
        abort();
    frame_buffer = (uint8_t *)heap_caps_malloc(FRAME_SIZE, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!frame_buffer)
        abort();
    ESP_LOGI(TAG, "frame_buffer      = %p", frame_buffer);
    ESP_LOGI(TAG, "rgb_buffer        = %p", rgb_buffer);
    ESP_LOGI(TAG, "resized_buffer    = %p", resized_buffer);
    ESP_LOGI(TAG, "resized_id_buffer = %p", resized_id_buffer);
    ESP_LOGI(TAG, "input_tensor_test = %p", input_tensor_test);
    ESP_LOGI(TAG, "input_tensor_id   = %p", input_tensor_id);

    // ---------------- CAMERA ----------------
    if (!camera_init())
    {
        ESP_LOGE(TAG, "Camera init failed");
        abort();
    }

    // ---------------- INFERENCE ----------------

    if (!inference_init())
    {
        ESP_LOGE(TAG, "Inference init failed");
        abort();
    }
    // Identify face
    if (!face_id_init())
    {
        ESP_LOGE(TAG, "Face ID init failed");
        abort();
    }

    // ---------------- USB ----------------
    usb_serial_jtag_driver_config_t cfg = {
        .tx_buffer_size = 512,
        .rx_buffer_size = 512,
    };

    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&cfg));

    /*
    printf("Send 'S' to start.\n");

    char c;
    do
    {
        usb_serial_jtag_read_bytes(&c, 1, portMAX_DELAY);
    } while (c != 'S');
     */
}

// --------------------------------------------------
// MAIN LOOP
// --------------------------------------------------
void loop()
{
    // 1. Capture frame (RGB565)
    if (!camera_capture_frame(frame_buffer))
    {
        ESP_LOGE(TAG, "Camera capture failed");
        vTaskDelay(pdMS_TO_TICKS(1000));
        return;
    }

    // 2. Preprocess (RGB565 → RGB888 → resize → INT8)

    image_preprocess(
        frame_buffer,
        rgb_buffer,
        resized_buffer,
        resized_id_buffer,
        input_tensor_test,
        input_tensor_id);
    /*
        uint16_t *px = (uint16_t *)frame_buffer;

        ESP_LOGI(TAG, "CAM PIXELS: %04X %04X %04X %04X",
                 px[0], px[1], px[2], px[3]);
        ESP_LOGI(TAG, "frame_buffer ptr = %p", frame_buffer);
        ESP_LOGI(TAG, "input_tensor_test ptr = %p", input_tensor_test);

        ESP_LOGI(TAG, "input_tensor_test[0..4] = %d %d %d %d %d",
                 input_tensor_test[0],
                 input_tensor_test[1],
                 input_tensor_test[2],
                 input_tensor_test[3],
                 input_tensor_test[4]);

        // Debug
        ESP_LOGI(TAG, "input_tensor_test ptr = %p", input_tensor_test);
     */
    // 3. Inference

    inference_set_input(input_tensor_test);

    // 4. Find best class
    int face = 0;
    float score = 0.0f;
    auto start = std::chrono::high_resolution_clock::now();

    if (!inference_predict_binary(&score))
        return;
    auto end = std::chrono::high_resolution_clock::now();
    std::chrono::duration<double> duration = end - start;

    face = (score > 0.5f) ? 1 : 0;
    auto start2 = std::chrono::high_resolution_clock::now();

    if (face == 1)
    {
        // 5. Print result
        char msg[128];
        int len = snprintf(msg, sizeof(msg),
                           "\n=== RESULT ===\nClass: No-face  \nConfidence: %.2f\n",
                           score);
        usb_serial_jtag_write_bytes(msg, len, pdMS_TO_TICKS(1000));
    }
    else
    {

        char msg[128];
        int len = snprintf(msg, sizeof(msg),
                           "\n=== RESULT ===\n \n Face detected! \n Class: %d\nConfidence: %.2f\n",
                           face, score);
        usb_serial_jtag_write_bytes(msg, len, pdMS_TO_TICKS(1000));

        // If face detected, run face ID model

        face_id_set_input(input_tensor_id);
        float face_id_score[NUM_CLASSES2] = {0};
        if (!face_id_predict(face_id_score))
            return;
        char id_msg[128];
        evaluate_face_id(face_id_score, id_msg);

        usb_serial_jtag_write_bytes(id_msg, strlen(id_msg), pdMS_TO_TICKS(1000));
    }
    auto end2 = std::chrono::high_resolution_clock::now();
    std::chrono::duration<double> duration2 = end2 - start2;
    ESP_LOGI(TAG, "Face Inference time: %.2f ms \n", duration.count() * 1000);

    ESP_LOGI(TAG, "Face ID Inference time: %.2f ms\n", duration2.count() * 1000);

    // 6. Optional debug streaming
    if (DEBUG_MODE == 1)
        send_frame(frame_buffer, FRAME_SIZE);
    else if (DEBUG_MODE == 2)
        send_frame(rgb_buffer, RGB_SIZE);
    else if (DEBUG_MODE == 3)
        send_frame(resized_buffer, IMAGE_SIZE * 3);
    else if (DEBUG_MODE == 4)
        send_frame(resized_id_buffer, IMAGE_WIDTH2 * IMAGE_HEIGHT2 * 3);
    else if (DEBUG_MODE == 99){

    }

    // 7. Delay
    vTaskDelay(pdMS_TO_TICKS(1000));
}

// --------------------------------------------------
// ENTRY POINT
// --------------------------------------------------
extern "C" void app_main()
{
    setup();

    while (true)
    {
        loop();
    }
}
