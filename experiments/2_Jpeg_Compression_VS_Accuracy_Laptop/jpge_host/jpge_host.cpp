// Host build of the ESP32 camera JPEG path (esp32-camera conversions/to_jpg.cpp).
// Compiled together with the firmware's own jpge.cpp so encoded bytes match the device.
#include <stdint.h>
#include <string.h>

#include "jpge.h"

#if defined(_WIN32)
#define JPGE_EXPORT extern "C" __declspec(dllexport)
#else
#define JPGE_EXPORT extern "C" __attribute__((visibility("default")))
#endif

namespace
{
class buffer_stream : public jpge::output_stream
{
public:
    buffer_stream(uint8_t *buffer, size_t capacity) : buffer_(buffer), capacity_(capacity), size_(0), overflow_(false) {}

    bool put_buf(const void *data, int len) override
    {
        if (len < 0 || static_cast<size_t>(len) > capacity_ - size_)
        {
            overflow_ = true;
            return false;
        }
        memcpy(buffer_ + size_, data, static_cast<size_t>(len));
        size_ += static_cast<size_t>(len);
        return true;
    }

    jpge::uint get_size() const override { return static_cast<jpge::uint>(size_); }
    bool overflow() const { return overflow_; }

private:
    uint8_t *buffer_;
    size_t capacity_;
    size_t size_;
    bool overflow_;
};

// Same expansion as to_jpg.cpp convert_line_format() for big-endian RGB565:
// low bits are zero-filled, not bit-replicated.
void rgb565_be_line_to_rgb888(const uint8_t *src, uint8_t *dst, int width)
{
    for (int i = 0, o = 0; i < width * 2; i += 2)
    {
        dst[o++] = src[i] & 0xF8;
        dst[o++] = (src[i] & 0x07) << 5 | (src[i + 1] & 0xE0) >> 3;
        dst[o++] = (src[i + 1] & 0x1F) << 3;
    }
}
} // namespace

// Returns the JPEG size in bytes, or -1 on failure (including insufficient capacity).
JPGE_EXPORT int jpge_encode_rgb565_be(const uint8_t *src, int width, int height, int quality,
                                      uint8_t *out, int capacity)
{
    if (src == nullptr || out == nullptr || width <= 0 || height <= 0 || capacity <= 0)
    {
        return -1;
    }
    if (!quality)
    {
        quality = 1;
    }
    else if (quality > 100)
    {
        quality = 100;
    }

    jpge::params params;
    params.m_subsampling = jpge::H2V2;
    params.m_quality = quality;

    buffer_stream stream(out, static_cast<size_t>(capacity));
    jpge::jpeg_encoder encoder;
    if (!encoder.init(&stream, width, height, 3, params))
    {
        return -1;
    }

    uint8_t *line = new uint8_t[static_cast<size_t>(width) * 3];
    bool ok = true;
    for (int y = 0; y < height && ok; ++y)
    {
        rgb565_be_line_to_rgb888(src + static_cast<size_t>(y) * width * 2, line, width);
        ok = encoder.process_scanline(line);
    }
    delete[] line;
    ok = ok && encoder.process_scanline(nullptr);
    encoder.deinit();
    if (!ok || stream.overflow())
    {
        return -1;
    }
    return static_cast<int>(stream.get_size());
}
