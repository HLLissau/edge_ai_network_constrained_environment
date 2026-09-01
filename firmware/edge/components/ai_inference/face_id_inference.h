#pragma once

#include <stddef.h>

bool face_id_init();
bool face_id_set_input(const int8_t *data);
bool face_id_predict(float *prediction, size_t prediction_count);
const char *face_id_class_name(int class_index);
bool face_id_get_input_quantization(float *scale, int *zero_point);
void face_id_deinit(void);