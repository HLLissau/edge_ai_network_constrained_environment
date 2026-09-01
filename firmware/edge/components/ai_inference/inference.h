#pragma once
bool inference_init();
bool inference_set_input(const int8_t *data);
bool inference_predict_binary(float *face_prob);
bool inference_get_input_quantization(float *scale, int *zero_point);
void inference_deinit(void);
