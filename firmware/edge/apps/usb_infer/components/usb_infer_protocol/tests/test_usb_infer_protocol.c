#include <stdio.h>
#include <string.h>

#include "usb_infer_protocol.h"

static int failures;

#define CHECK(cond)                                                              \
    do {                                                                         \
        if (!(cond)) {                                                           \
            fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); \
            ++failures;                                                          \
        }                                                                        \
    } while (0)

#define MAX_EVENTS 8
#define IMG_REQUEST_SIZE (USB_INFER_IMG_HEADER_SIZE + USB_INFER_FRAME_BYTES)

typedef struct {
    usb_infer_event_t events[MAX_EVENTS];
    int count;
} events_t;

static uint8_t frame[USB_INFER_FRAME_BYTES];
static uint8_t payload[USB_INFER_FRAME_BYTES];
static uint8_t request[IMG_REQUEST_SIZE];

static void put_le32(uint8_t *p, uint32_t v)
{
    for (int i = 0; i < 4; ++i) {
        p[i] = (uint8_t)(v >> (8 * i));
    }
}

static void make_img_header(uint8_t out[USB_INFER_IMG_HEADER_SIZE], uint32_t seq, uint32_t len, uint32_t crc)
{
    memcpy(out, "IMG1", 4);
    put_le32(out + 4, seq);
    put_le32(out + 8, len);
    put_le32(out + 12, crc);
}

static void make_info_request(uint8_t out[USB_INFER_INFO_REQUEST_SIZE], uint32_t seq)
{
    memcpy(out, "INF1", 4);
    put_le32(out + 4, seq);
}

static void make_payload(uint8_t salt)
{
    for (size_t i = 0; i < sizeof(payload); ++i) {
        payload[i] = (uint8_t)(i * 7 + salt);
    }
}

/* Builds a full IMG1 request around `payload`; `crc_delta` corrupts the CRC. */
static size_t make_img_request(uint32_t seq, uint32_t crc_delta)
{
    make_img_header(request, seq, USB_INFER_FRAME_BYTES, usb_infer_crc32(0, payload, sizeof(payload)) + crc_delta);
    memcpy(request + USB_INFER_IMG_HEADER_SIZE, payload, sizeof(payload));
    return IMG_REQUEST_SIZE;
}

/* Feeds `data` in chunks of `chunk` bytes, collecting every event. */
static void feed(usb_infer_parser_t *parser, const uint8_t *data, size_t len, size_t chunk, events_t *out)
{
    for (size_t offset = 0; offset < len; offset += chunk) {
        const size_t n = len - offset < chunk ? len - offset : chunk;
        size_t done = 0;
        while (done < n) {
            usb_infer_event_t event;
            done += usb_infer_parser_feed(parser, data + offset + done, n - done, &event);
            if (event.type != USB_INFER_EVENT_NONE && out->count < MAX_EVENTS) {
                out->events[out->count++] = event;
            }
        }
    }
}

static void new_parser(usb_infer_parser_t *parser, events_t *out)
{
    usb_infer_parser_init(parser, frame);
    memset(frame, 0, sizeof(frame));
    memset(out, 0, sizeof(*out));
}

static int event_is(const events_t *e, int index, usb_infer_event_type_t type, uint32_t seq, usb_infer_status_t status)
{
    return e->count > index && e->events[index].type == type && e->events[index].seq == seq &&
           e->events[index].status == status;
}

static void test_crc32(void)
{
    CHECK(usb_infer_crc32(0, (const uint8_t *)"123456789", 9) == 0xCBF43926u);
    CHECK(usb_infer_crc32(0, NULL, 0) == 0);
    const uint32_t partial = usb_infer_crc32(0, (const uint8_t *)"12345", 5);
    CHECK(usb_infer_crc32(partial, (const uint8_t *)"6789", 4) == 0xCBF43926u);
}

static void test_golden_vectors(void)
{
    static const uint8_t img_header[] = {0x49, 0x4d, 0x47, 0x31, 0x05, 0x00, 0x00, 0x00,
                                         0x00, 0x88, 0x01, 0x00, 0x26, 0x39, 0xf4, 0xcb};
    static const uint8_t info_request[] = {0x49, 0x4e, 0x46, 0x31, 0x09, 0x00, 0x00, 0x00};
    static const uint8_t info_response[] = {0x4e, 0x46, 0x4f, 0x31, 0x09, 0x00, 0x00, 0x00, 0x00, 0x88, 0x01, 0x00,
                                            0x18, 0x7d, 0x0f, 0x00, 0xef, 0xbe, 0xad, 0xde, 0x0a, 0x01, 0x00, 0x00};
    static const uint8_t result_ok[] = {
        0x52, 0x45, 0x53, 0x31, 0x05, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x88, 0xf5, 0x04, 0x00,
        0x20, 0x29, 0x1b, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x3f, 0x00, 0x00, 0x80, 0x3e,
        0x00, 0x00, 0x00, 0x3e, 0x00, 0x00, 0x80, 0x3d, 0x00, 0x00, 0x00, 0x3d, 0x00, 0x00, 0x80, 0x3c,
        0x00, 0x00, 0x00, 0x3c, 0x00, 0x00, 0x80, 0x3b, 0x00, 0x00, 0x00, 0x3b};
    static const uint8_t logits_wire[] = {
        0x00, 0x00, 0x80, 0xbf, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x80, 0x3f,
        0x00, 0x00, 0x00, 0x40, 0x00, 0x00, 0x00, 0xc0, 0x00, 0x00, 0x00, 0x3f,
        0x00, 0x00, 0x00, 0xbf, 0x00, 0x00, 0x80, 0x40, 0x00, 0x00, 0x00, 0x41,
        0x00, 0x00, 0x00, 0xc1};
    uint8_t out[USB_INFER_RESULT_V2_SIZE];

    CHECK(USB_INFER_FRAME_BYTES == 100352);
    CHECK(sizeof(result_ok) == USB_INFER_RESULT_SIZE);

    make_img_header(out, 5, USB_INFER_FRAME_BYTES, 0xCBF43926u);
    CHECK(memcmp(out, img_header, sizeof(img_header)) == 0);
    make_info_request(out, 9);
    CHECK(memcmp(out, info_request, sizeof(info_request)) == 0);

    usb_infer_encode_info(out, 9, 1015064, 0xDEADBEEFu);
    CHECK(memcmp(out, info_response, sizeof(info_response)) == 0);

    const usb_infer_result_t result = {
        .top_class = 1,
        .preprocess_us = 325000,
        .invoke_us = 1780000,
        .scores = {0.0f, 0.5f, 0.25f, 0.125f, 0.0625f, 0.03125f, 0.015625f, 0.0078125f, 0.00390625f, 0.001953125f},
        .logits = {-1.0f, 0.0f, 1.0f, 2.0f, -2.0f, 0.5f, -0.5f, 4.0f, 8.0f, -8.0f},
    };
    usb_infer_encode_result(out, 5, &result);
    CHECK(memcmp(out, result_ok, sizeof(result_ok)) == 0);

    usb_infer_encode_result_v2(out, 5, &result);
    CHECK(memcmp(out, "RES2", 4) == 0);
    CHECK(memcmp(out + 4, result_ok + 4, sizeof(result_ok) - 4) == 0);
    CHECK(memcmp(out + USB_INFER_RESULT_SIZE, logits_wire, sizeof(logits_wire)) == 0);

    uint8_t expected_error[USB_INFER_RESULT_SIZE] = {'R', 'E', 'S', '1', 6, 0, 0, 0, USB_INFER_STATUS_BAD_CRC};
    usb_infer_encode_error(out, 6, USB_INFER_STATUS_BAD_CRC);
    CHECK(memcmp(out, expected_error, sizeof(expected_error)) == 0);
    uint8_t expected_error_v2[USB_INFER_RESULT_V2_SIZE] = {'R', 'E', 'S', '2', 6, 0, 0, 0, USB_INFER_STATUS_BAD_CRC};
    usb_infer_encode_error_v2(out, 6, USB_INFER_STATUS_BAD_CRC);
    CHECK(memcmp(out, expected_error_v2, sizeof(expected_error_v2)) == 0);
}

static void test_v2_requests(void)
{
    usb_infer_parser_t parser;
    events_t events;

    make_payload(7);
    make_img_request(10, 0);
    request[3] = '2';
    new_parser(&parser, &events);
    feed(&parser, request, IMG_REQUEST_SIZE, 17, &events);
    CHECK(event_is(&events, 0, USB_INFER_EVENT_IMAGE, 10, USB_INFER_STATUS_OK));
    CHECK(events.events[0].include_logits);

    make_img_request(11, 1);
    request[3] = '2';
    feed(&parser, request, IMG_REQUEST_SIZE, 512, &events);
    CHECK(event_is(&events, 1, USB_INFER_EVENT_REJECTED, 11, USB_INFER_STATUS_BAD_CRC));
    CHECK(events.events[1].include_logits);

    make_img_request(12, 0);
    feed(&parser, request, IMG_REQUEST_SIZE, 512, &events);
    CHECK(event_is(&events, 2, USB_INFER_EVENT_IMAGE, 12, USB_INFER_STATUS_OK));
    CHECK(!events.events[2].include_logits);
}

static void test_image_request_any_chunking(void)
{
    static const size_t chunks[] = {1, 2, 3, 7, 15, 16, 17, 64, 512, 4096, IMG_REQUEST_SIZE};
    usb_infer_parser_t parser;
    events_t events;

    make_payload(3);
    make_img_request(5, 0);
    for (size_t i = 0; i < sizeof(chunks) / sizeof(chunks[0]); ++i) {
        new_parser(&parser, &events);
        feed(&parser, request, IMG_REQUEST_SIZE, chunks[i], &events);
        CHECK(events.count == 1);
        CHECK(event_is(&events, 0, USB_INFER_EVENT_IMAGE, 5, USB_INFER_STATUS_OK));
        CHECK(memcmp(frame, payload, sizeof(payload)) == 0);
    }
}

static void test_split_chunks(void)
{
    static const size_t cuts[] = {4, 12, 16, 17, 50000, IMG_REQUEST_SIZE - 1};
    usb_infer_parser_t parser;
    events_t events;

    make_payload(11);
    make_img_request(77, 0);
    for (size_t i = 0; i < sizeof(cuts) / sizeof(cuts[0]); ++i) {
        new_parser(&parser, &events);
        feed(&parser, request, cuts[i], cuts[i], &events);
        CHECK(events.count == 0);
        feed(&parser, request + cuts[i], IMG_REQUEST_SIZE - cuts[i], IMG_REQUEST_SIZE, &events);
        CHECK(event_is(&events, 0, USB_INFER_EVENT_IMAGE, 77, USB_INFER_STATUS_OK));
        CHECK(events.count == 1);
    }
}

static void test_info_request(void)
{
    uint8_t info[USB_INFER_INFO_REQUEST_SIZE];
    usb_infer_parser_t parser;
    events_t events;

    make_info_request(info, 9);
    new_parser(&parser, &events);
    feed(&parser, info, sizeof(info), 1, &events);
    CHECK(events.count == 1);
    CHECK(event_is(&events, 0, USB_INFER_EVENT_INFO, 9, USB_INFER_STATUS_OK));
}

static void test_feed_stops_after_each_request(void)
{
    uint8_t data[USB_INFER_INFO_REQUEST_SIZE + 1];
    usb_infer_parser_t parser;
    usb_infer_event_t event;

    make_info_request(data, 4);
    data[USB_INFER_INFO_REQUEST_SIZE] = 'x';
    usb_infer_parser_init(&parser, frame);
    CHECK(usb_infer_parser_feed(&parser, data, sizeof(data), &event) == USB_INFER_INFO_REQUEST_SIZE);
    CHECK(event.type == USB_INFER_EVENT_INFO && event.seq == 4);
    CHECK(usb_infer_parser_feed(&parser, data + USB_INFER_INFO_REQUEST_SIZE, 1, &event) == 1);
    CHECK(event.type == USB_INFER_EVENT_NONE);
}

static void test_garbage_before_magic(void)
{
    /* Repeated partial magics must not hide the real one (sliding window). */
    static const uint8_t garbage[] = {0x00, 'I', 'M', 'G', 'I', 'M', 'G', 'I', 'N', 'F', 'I', 'N', 'F', 0xFF, 'I', 'I', 'N'};
    uint8_t info[USB_INFER_INFO_REQUEST_SIZE];
    uint8_t stream[sizeof(garbage) + sizeof(info)];
    usb_infer_parser_t parser;
    events_t events;

    make_info_request(info, 21);
    memcpy(stream, garbage, sizeof(garbage));
    memcpy(stream + sizeof(garbage), info, sizeof(info));
    for (size_t chunk = 1; chunk <= 5; chunk += 4) {
        new_parser(&parser, &events);
        feed(&parser, stream, sizeof(stream), chunk, &events);
        CHECK(events.count == 1);
        CHECK(event_is(&events, 0, USB_INFER_EVENT_INFO, 21, USB_INFER_STATUS_OK));
    }

    /* A stream that only ever holds partial magics produces nothing. */
    new_parser(&parser, &events);
    feed(&parser, garbage, sizeof(garbage), 1, &events);
    CHECK(events.count == 0);
}

static void test_wrong_magic_is_skipped(void)
{
    static const uint8_t wrong[] = {'I', 'M', 'G', '3', 1, 0, 0, 0, 'X', 'N', 'F', '1', 2, 0, 0, 0, 'i', 'n', 'f', '1'};
    uint8_t info[USB_INFER_INFO_REQUEST_SIZE];
    usb_infer_parser_t parser;
    events_t events;

    new_parser(&parser, &events);
    feed(&parser, wrong, sizeof(wrong), 3, &events);
    CHECK(events.count == 0);
    make_info_request(info, 8);
    feed(&parser, info, sizeof(info), 3, &events);
    CHECK(events.count == 1);
    CHECK(event_is(&events, 0, USB_INFER_EVENT_INFO, 8, USB_INFER_STATUS_OK));
}

static void test_bad_length_resynchronises(void)
{
    static const uint32_t bad_lengths[] = {0, USB_INFER_FRAME_BYTES - 1, USB_INFER_FRAME_BYTES + 1, 0xFFFFFFFFu};
    uint8_t header[USB_INFER_IMG_HEADER_SIZE];
    uint8_t stream[USB_INFER_IMG_HEADER_SIZE + 300 + USB_INFER_INFO_REQUEST_SIZE];
    usb_infer_parser_t parser;
    events_t events;

    for (size_t i = 0; i < sizeof(bad_lengths) / sizeof(bad_lengths[0]); ++i) {
        make_img_header(header, 30 + (uint32_t)i, bad_lengths[i], 0x12345678u);
        memcpy(stream, header, sizeof(header));
        memset(stream + sizeof(header), 0xA5, 300);
        make_info_request(stream + sizeof(header) + 300, 99);

        new_parser(&parser, &events);
        feed(&parser, stream, sizeof(stream), 1, &events);
        CHECK(events.count == 2);
        CHECK(event_is(&events, 0, USB_INFER_EVENT_REJECTED, 30 + (uint32_t)i, USB_INFER_STATUS_BAD_LENGTH));
        CHECK(event_is(&events, 1, USB_INFER_EVENT_INFO, 99, USB_INFER_STATUS_OK));
    }
}

static void test_bad_crc_then_good_request(void)
{
    usb_infer_parser_t parser;
    events_t events;

    make_payload(5);
    new_parser(&parser, &events);
    make_img_request(12, 1);
    feed(&parser, request, IMG_REQUEST_SIZE, 512, &events);
    CHECK(events.count == 1);
    CHECK(event_is(&events, 0, USB_INFER_EVENT_REJECTED, 12, USB_INFER_STATUS_BAD_CRC));

    make_img_request(13, 0);
    feed(&parser, request, IMG_REQUEST_SIZE, 512, &events);
    CHECK(events.count == 2);
    CHECK(event_is(&events, 1, USB_INFER_EVENT_IMAGE, 13, USB_INFER_STATUS_OK));
}

static void test_back_to_back_requests(void)
{
    static uint8_t stream[2 * IMG_REQUEST_SIZE + USB_INFER_INFO_REQUEST_SIZE];
    usb_infer_parser_t parser;
    events_t events;

    make_payload(9);
    make_img_request(1, 0);
    memcpy(stream, request, IMG_REQUEST_SIZE);
    make_info_request(stream + IMG_REQUEST_SIZE, 2);
    make_img_request(3, 1);
    memcpy(stream + IMG_REQUEST_SIZE + USB_INFER_INFO_REQUEST_SIZE, request, IMG_REQUEST_SIZE);

    for (size_t chunk = 1; chunk <= sizeof(stream); chunk = chunk * 101 + 1) {
        new_parser(&parser, &events);
        feed(&parser, stream, sizeof(stream), chunk, &events);
        CHECK(events.count == 3);
        CHECK(event_is(&events, 0, USB_INFER_EVENT_IMAGE, 1, USB_INFER_STATUS_OK));
        CHECK(event_is(&events, 1, USB_INFER_EVENT_INFO, 2, USB_INFER_STATUS_OK));
        CHECK(event_is(&events, 2, USB_INFER_EVENT_REJECTED, 3, USB_INFER_STATUS_BAD_CRC));
    }
}

static void test_idle_timeout(void)
{
    uint8_t info[USB_INFER_INFO_REQUEST_SIZE];
    usb_infer_parser_t parser;
    events_t events;

    make_payload(1);
    make_img_request(40, 0);
    make_info_request(info, 41);

    /* Not idle long enough: the upload continues. */
    new_parser(&parser, &events);
    feed(&parser, request, 60000, 4096, &events);
    CHECK(!usb_infer_parser_idle(&parser, USB_INFER_IDLE_TIMEOUT_MS - 1));
    feed(&parser, request + 60000, IMG_REQUEST_SIZE - 60000, 4096, &events);
    CHECK(event_is(&events, 0, USB_INFER_EVENT_IMAGE, 40, USB_INFER_STATUS_OK));

    /* Idle: the partial upload is dropped and its remaining bytes are skipped. */
    new_parser(&parser, &events);
    feed(&parser, request, 60000, 4096, &events);
    CHECK(usb_infer_parser_idle(&parser, USB_INFER_IDLE_TIMEOUT_MS));
    CHECK(!usb_infer_parser_idle(&parser, USB_INFER_IDLE_TIMEOUT_MS));
    feed(&parser, request + 60000, IMG_REQUEST_SIZE - 60000, 4096, &events);
    CHECK(events.count == 0);
    feed(&parser, info, sizeof(info), 1, &events);
    CHECK(events.count == 1);
    CHECK(event_is(&events, 0, USB_INFER_EVENT_INFO, 41, USB_INFER_STATUS_OK));

    /* A half-received header is dropped as well. */
    new_parser(&parser, &events);
    feed(&parser, request, 9, 9, &events);
    CHECK(usb_infer_parser_idle(&parser, USB_INFER_IDLE_TIMEOUT_MS));
    feed(&parser, info, sizeof(info), 8, &events);
    CHECK(event_is(&events, 0, USB_INFER_EVENT_INFO, 41, USB_INFER_STATUS_OK));

    /* So is a partial magic that would otherwise join the next stream. */
    new_parser(&parser, &events);
    feed(&parser, info, 3, 3, &events);
    CHECK(!usb_infer_parser_idle(&parser, USB_INFER_IDLE_TIMEOUT_MS));
    feed(&parser, info + 3, sizeof(info) - 3, 1, &events);
    CHECK(events.count == 0);
}

int main(void)
{
    test_crc32();
    test_golden_vectors();
    test_v2_requests();
    test_image_request_any_chunking();
    test_split_chunks();
    test_info_request();
    test_feed_stops_after_each_request();
    test_garbage_before_magic();
    test_wrong_magic_is_skipped();
    test_bad_length_resynchronises();
    test_bad_crc_then_good_request();
    test_back_to_back_requests();
    test_idle_timeout();

    if (failures != 0) {
        fprintf(stderr, "%d check(s) failed\n", failures);
        return 1;
    }
    puts("usb_infer_protocol: all tests passed");
    return 0;
}
