#include "lora_rfm96w.h"
#include "lora_profile.h"

#include <string.h>

#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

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
#define RFM96W_REG_PACKET_RSSI_VALUE 0x1A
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
#define RFM96W_REG_PA_DAC 0x4D

#define RFM96W_MODE_SLEEP 0x00
#define RFM96W_MODE_STDBY 0x01
#define RFM96W_MODE_TX 0x03
#define RFM96W_MODE_RX_CONTINUOUS 0x05
#define RFM96W_MODE_LONG_RANGE 0x80

#define RFM96W_IRQ_RX_DONE 0x40
#define RFM96W_IRQ_PAYLOAD_CRC_ERROR 0x20
#define RFM96W_IRQ_VALID_HEADER 0x10
#define RFM96W_IRQ_TX_DONE 0x08
#define RFM96W_IRQ_FHSS_CHANGE_CHANNEL 0x02
#define RFM96W_IRQ_CAD_DETECTED 0x01
#define RFM96W_RX_PAYLOAD_CRC_ON 0x40
#define RFM96W_MODEM_PAYLOAD_CRC_ON 0x04
#define RFM96W_TX_TIMEOUT_MS 12000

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

    uint8_t bandwidth = lora_profile_bandwidth_code((uint32_t)(config->bandwidth_khz * 1000.0f));
    static const float bandwidth_table[] = {7.8f, 10.4f, 15.6f, 20.8f, 31.25f, 41.7f, 62.5f, 125.0f, 250.0f, 500.0f};
    radio->bandwidth_khz = bandwidth_table[bandwidth];
    const bool low_rate = lora_profile_low_data_rate(config->spreading_factor,
                                                     (uint32_t)(radio->bandwidth_khz * 1000.0f));
    write_register(radio, 0x26, low_rate ? 0x0C : 0x04);
    radio->spreading_factor = config->spreading_factor;
    radio->coding_rate = config->coding_rate;
    radio->preamble_length = config->preamble_length;
    uint8_t modulation_config_1 = read_register(radio, RFM96W_REG_MODULATION_CONFIG1);
    modulation_config_1 = (modulation_config_1 & 0x0F) | (bandwidth << 4);
    write_register(radio, RFM96W_REG_MODULATION_CONFIG1, modulation_config_1);
    modulation_config_1 = (modulation_config_1 & 0xF0) | (((config->coding_rate - 4) << 1) & 0x0E) |
                          (LORA_PROFILE_IMPLICIT_HEADER ? 1 : 0);
    write_register(radio, RFM96W_REG_MODULATION_CONFIG1, modulation_config_1);

    // RFM96W breakout modules only bond out PA_BOOST to the antenna (RFO is unconnected),
    // so PaSelect must always be set. Pout = OutputPower + 2 dBm for 2..17 dBm;
    // 18..20 dBm additionally requires RegPaDac high-power mode.
    int8_t power = config->tx_power;
    uint8_t pa_dac = 0x84;
    uint8_t pa_config;
    if (power > 17) {
        pa_dac = 0x87;
        pa_config = 0x80 | 0x0F;
    } else {
        pa_config = 0x80 | ((power < 2 ? 2 : power) - 2);
    }
    write_register(radio, RFM96W_REG_PA_DAC, pa_dac);
    write_register(radio, RFM96W_REG_PA_CONFIG, pa_config);
    write_register(radio, RFM96W_REG_SYNC_WORD, config->sync_word);
    write_register(radio, RFM96W_REG_PREAMBLE_MSB, (config->preamble_length >> 8) & 0xFF);
    write_register(radio, RFM96W_REG_PREAMBLE_LSB, config->preamble_length & 0xFF);
    write_register(radio, RFM96W_REG_MAX_PAYLOAD_LENGTH, 0xFF);
    write_register(radio, RFM96W_REG_DIO_MAPPING1, 0x00);
}

uint8_t lora_rfm96w_read_register(lora_rfm96w_t *radio, uint8_t reg)
{
    return radio != NULL && radio->spi_handle != NULL ? read_register(radio, reg) : 0;
}

bool lora_rfm96w_init(lora_rfm96w_t *radio, const lora_rfm96w_config_t *config)
{
    if (radio == NULL || config == NULL) {
        return false;
    }
    if (config->spreading_factor < 7 || config->spreading_factor > 12 ||
        config->bandwidth_khz <= 0.0f || config->coding_rate < 5 ||
        config->coding_rate > 8 || config->preamble_length < 6 ||
        config->duty_cycle_percent > 100) {
        ESP_LOGE(TAG, "Invalid LoRa radio configuration");
        return false;
    }

    memset(radio, 0, sizeof(*radio));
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
    uint8_t version = read_register(radio, RFM96W_REG_VERSION);
    ESP_LOGI(TAG, "SX1276 startup: version=0x%02X, SPI=%d Hz", version, config->clock_speed_hz);
    if (config->verify_version && version != 0x12) {
        lora_rfm96w_deinit(radio);
        return false;
    }

    set_mode(radio, RFM96W_MODE_SLEEP);
    configure_radio(radio, config);
    set_mode(radio, RFM96W_MODE_RX_CONTINUOUS);
    ESP_LOGI(TAG, "LoRa profile: %.2f MHz, SF%u, BW%.0f kHz, CR4/%u, preamble %u, PA_BOOST %d dBm, duty %u%%",
             config->frequency_mhz, config->spreading_factor, radio->bandwidth_khz,
             config->coding_rate, config->preamble_length, config->tx_power, config->duty_cycle_percent);
    ESP_LOGI(TAG, "SX1276 config: op=0x%02X frf=%02X%02X%02X modem1=0x%02X modem2=0x%02X pa=0x%02X sync=0x%02X irq=0x%02X",
             read_register(radio, RFM96W_REG_OP_MODE),
             read_register(radio, RFM96W_REG_FRF_MSB),
             read_register(radio, RFM96W_REG_FRF_MID),
             read_register(radio, RFM96W_REG_FRF_LSB),
             read_register(radio, RFM96W_REG_MODULATION_CONFIG1),
             read_register(radio, RFM96W_REG_MODULATION_CONFIG2),
             read_register(radio, RFM96W_REG_PA_CONFIG),
             read_register(radio, RFM96W_REG_SYNC_WORD),
             read_register(radio, RFM96W_REG_IRQ_FLAGS));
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

    set_mode(radio, RFM96W_MODE_TX);
    TickType_t deadline = xTaskGetTickCount() + pdMS_TO_TICKS(RFM96W_TX_TIMEOUT_MS);
    while (!(read_register(radio, RFM96W_REG_IRQ_FLAGS) & RFM96W_IRQ_TX_DONE)) {
        if (xTaskGetTickCount() >= deadline) {
            set_mode(radio, RFM96W_MODE_RX_CONTINUOUS);
            return false;
        }
        vTaskDelay(2);
    }
    write_register(radio, RFM96W_REG_IRQ_FLAGS, RFM96W_IRQ_TX_DONE);
    set_mode(radio, RFM96W_MODE_RX_CONTINUOUS);
    return true;
}

bool lora_rfm96w_packet_available(lora_rfm96w_t *radio)
{
    static TickType_t last_status_log;

    if (radio == NULL || radio->spi_handle == NULL) {
        return false;
    }

    uint8_t irq_flags = read_register(radio, RFM96W_REG_IRQ_FLAGS);
    TickType_t now = xTaskGetTickCount();
    if (now - last_status_log >= pdMS_TO_TICKS(5000)) {
        last_status_log = now;
        ESP_LOGI(TAG, "SX1276 runtime: version=0x%02X op=0x%02X frf=%02X%02X%02X modem1=0x%02X modem2=0x%02X sync=0x%02X irq=0x%02X",
                 read_register(radio, RFM96W_REG_VERSION),
                 read_register(radio, RFM96W_REG_OP_MODE),
                 read_register(radio, RFM96W_REG_FRF_MSB),
                 read_register(radio, RFM96W_REG_FRF_MID),
                 read_register(radio, RFM96W_REG_FRF_LSB),
                 read_register(radio, RFM96W_REG_MODULATION_CONFIG1),
                 read_register(radio, RFM96W_REG_MODULATION_CONFIG2),
                 read_register(radio, RFM96W_REG_SYNC_WORD),
                 irq_flags);
    }
    if ((irq_flags & RFM96W_IRQ_RX_DONE) != 0) {
        return true;
    }
    uint8_t unexpected_flags = irq_flags & (uint8_t)~(RFM96W_IRQ_PAYLOAD_CRC_ERROR |
                                                       RFM96W_IRQ_VALID_HEADER |
                                                       RFM96W_IRQ_FHSS_CHANGE_CHANNEL |
                                                       RFM96W_IRQ_CAD_DETECTED);
    if ((irq_flags & RFM96W_IRQ_PAYLOAD_CRC_ERROR) != 0 || unexpected_flags != 0) {
        ESP_LOGW(TAG, "LoRa receive IRQ flags: 0x%02X%s", irq_flags,
                 (irq_flags & RFM96W_IRQ_PAYLOAD_CRC_ERROR) != 0 ? " (payload CRC error)" : "");
    }
    return false;
}

uint32_t lora_rfm96w_airtime_us(const lora_rfm96w_t *radio, size_t payload_length)
{
    if (radio == NULL || radio->bandwidth_khz <= 0.0f) {
        return 0;
    }
    const int64_t airtime = lora_profile_airtime_us(radio->spreading_factor,
        (uint32_t)(radio->bandwidth_khz * 1000.0f), radio->coding_rate,
        radio->preamble_length, payload_length);
    return airtime > 0 && airtime <= UINT32_MAX ? (uint32_t)airtime : 0;
}

bool lora_rfm96w_receive(lora_rfm96w_t *radio, uint8_t *buffer, size_t *length)
{
    if (radio == NULL || radio->spi_handle == NULL || buffer == NULL || length == NULL) {
        return false;
    }
    const uint8_t irq_flags = read_register(radio, RFM96W_REG_IRQ_FLAGS);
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
    radio->last_rssi_raw = read_register(radio, RFM96W_REG_PACKET_RSSI_VALUE);
    radio->last_rssi_dbm = (int8_t)(-164 + radio->last_rssi_raw);
    write_register(radio, RFM96W_REG_FIFO_ADDR_PTR, read_register(radio, RFM96W_REG_FIFO_RX_CURRENT_ADDR));
    uint8_t tx_buffer[1] = {RFM96W_REG_FIFO};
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

int8_t lora_rfm96w_last_rssi_dbm(const lora_rfm96w_t *radio)
{
    return radio != NULL ? radio->last_rssi_dbm : 0;
}

uint8_t lora_rfm96w_last_rssi_raw(const lora_rfm96w_t *radio)
{
    return radio != NULL ? radio->last_rssi_raw : 0;
}