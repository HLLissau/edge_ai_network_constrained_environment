#include "lora_rfm96w.h"

#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "esp_timer.h"

#define RFM96W_REG_FIFO 0x00
#define RFM96W_REG_OP_MODE 0x01
#define RFM96W_REG_FRF_MSB 0x06
#define RFM96W_REG_FRF_MID 0x07
#define RFM96W_REG_FRF_LSB 0x08
#define RFM96W_REG_PA_CONFIG 0x09
#define RFM96W_REG_FIFO_ADDR_PTR 0x0D
#define RFM96W_REG_FIFO_TX_BASE_ADDR 0x0E
#define RFM96W_REG_FIFO_RX_CURRENT_ADDR 0x10
#define RFM96W_REG_IRQ_FLAGS 0x12
#define RFM96W_REG_RX_NB_BYTES 0x13
#define RFM96W_REG_RSSI_VALUE 0x1B
#define RFM96W_REG_HOP_CHANNEL 0x1C
#define RFM96W_REG_MODULATION_CONFIG1 0x1D
#define RFM96W_REG_MODULATION_CONFIG2 0x1E
#define RFM96W_REG_PREAMBLE_MSB 0x20
#define RFM96W_REG_PREAMBLE_LSB 0x21
#define RFM96W_REG_PAYLOAD_LENGTH 0x22
#define RFM96W_REG_MAX_PAYLOAD_LENGTH 0x23
#define RFM96W_REG_SYNC_WORD 0x39
#define RFM96W_REG_DIO_MAPPING1 0x40
#define RFM96W_REG_VERSION 0x42

#define RFM96W_MODE_SLEEP 0x00
#define RFM96W_MODE_STDBY 0x01
#define RFM96W_MODE_TX 0x03
#define RFM96W_MODE_RX_CONTINUOUS 0x05
#define RFM96W_MODE_LONG_RANGE 0x80

#define RFM96W_IRQ_RX_DONE 0x40
#define RFM96W_IRQ_PAYLOAD_CRC_ERROR 0x20
#define RFM96W_IRQ_TX_DONE 0x08
#define RFM96W_RX_PAYLOAD_CRC_ON 0x40
#define RFM96W_MODEM_PAYLOAD_CRC_ON 0x04
static const char *TAG = "RFM96W";

static uint8_t read_register(lora_rfm96w_t *radio, uint8_t reg)
{
    uint8_t tx_buffer[2] = {reg & 0x7F, 0};
    uint8_t rx_buffer[2] = {0};
    spi_transaction_t transaction = {
        .length = 16,
        .tx_buffer = tx_buffer,
        .rx_buffer = rx_buffer,
    };

    return spi_device_polling_transmit(radio->spi_handle, &transaction) == ESP_OK ? rx_buffer[1] : 0;
}

static bool write_register(lora_rfm96w_t *radio, uint8_t reg, uint8_t value)
{
    uint8_t tx_buffer[2] = {reg | 0x80, value};
    spi_transaction_t transaction = {
        .length = 16,
        .tx_buffer = tx_buffer,
    };

    return spi_device_polling_transmit(radio->spi_handle, &transaction) == ESP_OK;
}

static void set_mode(lora_rfm96w_t *radio, uint8_t mode)
{
    write_register(radio, RFM96W_REG_OP_MODE, mode | RFM96W_MODE_LONG_RANGE);
    vTaskDelay(pdMS_TO_TICKS(1));
}

static void configure_radio(lora_rfm96w_t *radio, const lora_rfm96w_config_t *config)
{
    uint32_t frequency = (uint32_t)((config->frequency_mhz * 1000000.0f) / 61.03515625f);
    write_register(radio, RFM96W_REG_FRF_MSB, (frequency >> 16) & 0xFF);
    write_register(radio, RFM96W_REG_FRF_MID, (frequency >> 8) & 0xFF);
    write_register(radio, RFM96W_REG_FRF_LSB, frequency & 0xFF);

    uint8_t modulation_config_2 = read_register(radio, RFM96W_REG_MODULATION_CONFIG2);
    modulation_config_2 = (modulation_config_2 & 0x0B) |
                          ((config->spreading_factor << 4) & 0xF0) |
                          (LORA_PROFILE_PAYLOAD_CRC_ENABLED ? RFM96W_MODEM_PAYLOAD_CRC_ON : 0);
    write_register(radio, RFM96W_REG_MODULATION_CONFIG2, modulation_config_2);
    const bool low_rate = lora_profile_low_data_rate(config->spreading_factor,
                                                     (uint32_t)(config->bandwidth_khz * 1000.0f));
    write_register(radio, 0x26, low_rate ? 0x0C : 0x04);

    uint8_t bandwidth = lora_profile_bandwidth_code((uint32_t)(config->bandwidth_khz * 1000.0f));
    uint8_t modulation_config_1 = read_register(radio, RFM96W_REG_MODULATION_CONFIG1);
    modulation_config_1 = (modulation_config_1 & 0x0F) | (bandwidth << 4);
    write_register(radio, RFM96W_REG_MODULATION_CONFIG1, modulation_config_1);
    modulation_config_1 = (modulation_config_1 & 0xF0) | (((config->coding_rate - 4) << 1) & 0x0E) |
                          (LORA_PROFILE_IMPLICIT_HEADER ? 1 : 0);
    write_register(radio, RFM96W_REG_MODULATION_CONFIG1, modulation_config_1);

    uint8_t pa_config = 0;
    lora_pa_boost_register(config->tx_power, &pa_config);
    write_register(radio, 0x4D, 0x84);
    write_register(radio, RFM96W_REG_PA_CONFIG, pa_config);
    write_register(radio, RFM96W_REG_SYNC_WORD, config->sync_word);
    write_register(radio, RFM96W_REG_PREAMBLE_MSB, (config->preamble_length >> 8) & 0xFF);
    write_register(radio, RFM96W_REG_PREAMBLE_LSB, config->preamble_length & 0xFF);
    write_register(radio, RFM96W_REG_MAX_PAYLOAD_LENGTH, 0xFF);
    write_register(radio, RFM96W_REG_DIO_MAPPING1, 0x00);
}

bool lora_rfm96w_init(lora_rfm96w_t *radio, const lora_rfm96w_config_t *config)
{
    if (radio == NULL || config == NULL) {
        return false;
    }
    uint8_t pa_config;
    const uint32_t bandwidth_hz = (uint32_t)(config->bandwidth_khz * 1000.0f);
    const int64_t maximum_airtime = lora_airtime_us(config->spreading_factor, bandwidth_hz,
                                                  config->coding_rate, config->preamble_length, 255);
    if (!lora_pa_boost_register(config->tx_power, &pa_config) ||
        config->bandwidth_khz != LORA_PROFILE_BANDWIDTH_KHZ ||
        config->frequency_mhz != LORA_PROFILE_FREQUENCY_MHZ ||
        config->tx_power != LORA_PROFILE_TX_POWER_DBM ||
        maximum_airtime <= 0 || maximum_airtime >= LORA_TX_TIMEOUT_MS * 1000LL) {
        ESP_LOGE(TAG, "Unsupported common LoRa profile or SF outside 7-12");
        return false;
    }

    memset(radio, 0, sizeof(*radio));
    radio->config = *config;
    radio->spi_host = config->spi_host;
    radio->rst_pin = config->rst_pin;
    gpio_reset_pin(config->rst_pin);
    gpio_set_direction(config->rst_pin, GPIO_MODE_OUTPUT);
    gpio_set_level(config->rst_pin, 1);
    gpio_reset_pin(config->irq_pin);
    gpio_set_direction(config->irq_pin, GPIO_MODE_INPUT);

    spi_bus_config_t bus_config = {
        .miso_io_num = config->miso_pin,
        .mosi_io_num = config->mosi_pin,
        .sclk_io_num = config->sck_pin,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = 256,
    };
    spi_device_interface_config_t device_config = {
        .clock_speed_hz = config->clock_speed_hz,
        .mode = 0,
        .spics_io_num = config->cs_pin,
        .queue_size = 1,
    };
    if (spi_bus_initialize(config->spi_host, &bus_config, SPI_DMA_CH_AUTO) != ESP_OK) {
        return false;
    }
    radio->bus_initialized = true;
    if (spi_bus_add_device(config->spi_host, &device_config, &radio->spi_handle) != ESP_OK) {
        lora_rfm96w_deinit(radio);
        return false;
    }

    gpio_set_level(config->rst_pin, 0);
    vTaskDelay(pdMS_TO_TICKS(10));
    gpio_set_level(config->rst_pin, 1);
    vTaskDelay(pdMS_TO_TICKS(200));
    if (config->verify_version && read_register(radio, RFM96W_REG_VERSION) != 0x12) {
        lora_rfm96w_deinit(radio);
        return false;
    }

    set_mode(radio, RFM96W_MODE_SLEEP);
    configure_radio(radio, config);
    const uint8_t expected_modem_1 = (lora_profile_bandwidth_code(bandwidth_hz) << 4) |
                                     ((config->coding_rate - 4) << 1) |
                                     (LORA_PROFILE_IMPLICIT_HEADER ? 1 : 0);
    const uint8_t expected_modem_2 = (config->spreading_factor << 4) |
                                     (LORA_PROFILE_PAYLOAD_CRC_ENABLED ? RFM96W_MODEM_PAYLOAD_CRC_ON : 0);
    const uint8_t expected_modem_3 = lora_profile_low_data_rate(config->spreading_factor, bandwidth_hz) ?
                                     0x0C : 0x04;
    const uint32_t frequency = (uint32_t)((config->frequency_mhz * 1000000.0f) / 61.03515625f);
    if (read_register(radio, RFM96W_REG_PA_CONFIG) != pa_config ||
        read_register(radio, 0x4D) != 0x84 ||
        read_register(radio, RFM96W_REG_MODULATION_CONFIG1) != expected_modem_1 ||
        (read_register(radio, RFM96W_REG_MODULATION_CONFIG2) & 0xF4) != expected_modem_2 ||
        read_register(radio, 0x26) != expected_modem_3 ||
        read_register(radio, RFM96W_REG_FRF_MSB) != ((frequency >> 16) & 0xFF) ||
        read_register(radio, RFM96W_REG_FRF_MID) != ((frequency >> 8) & 0xFF) ||
        read_register(radio, RFM96W_REG_FRF_LSB) != (frequency & 0xFF)) {
        ESP_LOGE(TAG, "Radio configuration readback mismatch; refusing to transmit");
        lora_rfm96w_deinit(radio);
        return false;
    }
    set_mode(radio, RFM96W_MODE_RX_CONTINUOUS);
    lora_duty_budget_init(&radio->duty, LORA_PROFILE_DUTY_CYCLE_PERCENT, LORA_DUTY_WINDOW_S,
                          LORA_DUTY_REFILL_PERIOD_S, esp_timer_get_time());
    ESP_LOGI(TAG, "SRD profile: %.2f MHz, SF%u, BW%.0f kHz, CR4/%u, preamble %u, PA_BOOST %d dBm, duty %u%% "
             "(%lld s airtime budget over %d min, refilled every %d s)",
             config->frequency_mhz, config->spreading_factor, config->bandwidth_khz,
             config->coding_rate, config->preamble_length, config->tx_power, LORA_PROFILE_DUTY_CYCLE_PERCENT,
             (long long)(radio->duty.capacity_us / 1000000), LORA_DUTY_WINDOW_S / 60, LORA_DUTY_REFILL_PERIOD_S);
    return true;
}

void lora_rfm96w_deinit(lora_rfm96w_t *radio)
{
    if (radio == NULL) {
        return;
    }
    if (radio->spi_handle != NULL) {
        spi_bus_remove_device(radio->spi_handle);
        radio->spi_handle = NULL;
    }
    if (radio->bus_initialized) {
        spi_bus_free(radio->spi_host);
        radio->bus_initialized = false;
    }
}

bool lora_rfm96w_transmit(lora_rfm96w_t *radio, const uint8_t *data, size_t length)
{
    if (radio == NULL || radio->spi_handle == NULL || data == NULL || length == 0 || length > 255 ||
        read_register(radio, RFM96W_REG_VERSION) != 0x12) {
        return false;
    }
    const int64_t airtime = lora_airtime_us(radio->config.spreading_factor,
        (uint32_t)(radio->config.bandwidth_khz * 1000.0f), radio->config.coding_rate,
        radio->config.preamble_length, length);
    const int64_t wait_start_us = esp_timer_get_time();
    for (;;) {
        const int64_t remaining = lora_duty_budget_wait_us(&radio->duty, airtime, esp_timer_get_time());
        if (remaining <= 0) {
            break;
        }
        const uint32_t wait_ms = (uint32_t)((remaining + 999) / 1000);
        vTaskDelay(pdMS_TO_TICKS(wait_ms) + 1);
    }
    radio->duty_wait_us_total += esp_timer_get_time() - wait_start_us;

    set_mode(radio, RFM96W_MODE_STDBY);
    write_register(radio, RFM96W_REG_IRQ_FLAGS, 0xFF);
    write_register(radio, RFM96W_REG_FIFO_TX_BASE_ADDR, 0x00);
    write_register(radio, RFM96W_REG_FIFO_ADDR_PTR, 0x00);
    uint8_t tx_buffer[256] = {RFM96W_REG_FIFO | 0x80};
    memcpy(&tx_buffer[1], data, length);
    spi_transaction_t transaction = {.length = (length + 1) * 8, .tx_buffer = tx_buffer};
    if (spi_device_polling_transmit(radio->spi_handle, &transaction) != ESP_OK ||
        !write_register(radio, RFM96W_REG_PAYLOAD_LENGTH, length)) {
        return false;
    }

    const int64_t tx_start_us = esp_timer_get_time();
    radio->last_tx_started_us = tx_start_us;
    radio->airtime_us_total += airtime;
    set_mode(radio, RFM96W_MODE_TX);
    TickType_t deadline = xTaskGetTickCount() + pdMS_TO_TICKS(LORA_TX_TIMEOUT_MS);
    while (!(read_register(radio, RFM96W_REG_IRQ_FLAGS) & RFM96W_IRQ_TX_DONE)) {
        if (xTaskGetTickCount() >= deadline) {
            set_mode(radio, RFM96W_MODE_RX_CONTINUOUS);
            const int64_t tx_end_us = esp_timer_get_time();
            const int64_t elapsed = tx_end_us - tx_start_us;
            radio->tx_busy_us_total += elapsed;
            lora_duty_budget_charge(&radio->duty, elapsed > airtime ? elapsed : airtime, tx_end_us);
            ESP_LOGE(TAG, "Transmit timed out; airtime charged to duty budget");
            return false;
        }
        vTaskDelay(2);
    }
    write_register(radio, RFM96W_REG_IRQ_FLAGS, RFM96W_IRQ_TX_DONE);
    set_mode(radio, RFM96W_MODE_RX_CONTINUOUS);
    const int64_t tx_end_us = esp_timer_get_time();
    const int64_t elapsed = tx_end_us - tx_start_us;
    radio->tx_busy_us_total += elapsed;
    lora_duty_budget_charge(&radio->duty, elapsed > airtime ? elapsed : airtime, tx_end_us);
    return true;
}

bool lora_rfm96w_packet_available(lora_rfm96w_t *radio)
{
    return radio != NULL && radio->spi_handle != NULL &&
           (read_register(radio, RFM96W_REG_IRQ_FLAGS) & RFM96W_IRQ_RX_DONE) != 0;
}

bool lora_rfm96w_receive(lora_rfm96w_t *radio, uint8_t *buffer, size_t *length)
{
    if (radio == NULL || radio->spi_handle == NULL || buffer == NULL || length == NULL) {
        return false;
    }
    const uint8_t irq_flags = read_register(radio, RFM96W_REG_IRQ_FLAGS);
    if (!(irq_flags & RFM96W_IRQ_RX_DONE)) {
        return false;
    }
    if ((irq_flags & RFM96W_IRQ_PAYLOAD_CRC_ERROR) ||
        (LORA_PROFILE_PAYLOAD_CRC_ENABLED &&
         !(read_register(radio, RFM96W_REG_HOP_CHANNEL) & RFM96W_RX_PAYLOAD_CRC_ON))) {
        ESP_LOGW(TAG, "Discarded packet with missing or invalid payload CRC");
        write_register(radio, RFM96W_REG_IRQ_FLAGS, irq_flags);
        set_mode(radio, RFM96W_MODE_RX_CONTINUOUS);
        return false;
    }
    uint8_t received_length = read_register(radio, RFM96W_REG_RX_NB_BYTES);
    if (received_length == 0 || received_length > *length) {
        write_register(radio, RFM96W_REG_IRQ_FLAGS, read_register(radio, RFM96W_REG_IRQ_FLAGS));
        set_mode(radio, RFM96W_MODE_RX_CONTINUOUS);
        return false;
    }
    write_register(radio, RFM96W_REG_FIFO_ADDR_PTR, read_register(radio, RFM96W_REG_FIFO_RX_CURRENT_ADDR));
    uint8_t tx_buffer[256] = {RFM96W_REG_FIFO};
    uint8_t rx_buffer[256] = {0};
    spi_transaction_t transaction = {
        .length = (received_length + 1) * 8,
        .tx_buffer = tx_buffer,
        .rx_buffer = rx_buffer,
    };
    if (spi_device_polling_transmit(radio->spi_handle, &transaction) != ESP_OK) {
        write_register(radio, RFM96W_REG_IRQ_FLAGS, read_register(radio, RFM96W_REG_IRQ_FLAGS));
        set_mode(radio, RFM96W_MODE_RX_CONTINUOUS);
        return false;
    }
    memcpy(buffer, &rx_buffer[1], received_length);
    *length = received_length;
    write_register(radio, RFM96W_REG_IRQ_FLAGS, read_register(radio, RFM96W_REG_IRQ_FLAGS));
    set_mode(radio, RFM96W_MODE_RX_CONTINUOUS);
    return true;
}