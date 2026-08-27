#pragma once
bool inference_init();
int8_t *inference_put_features(const float *features);
bool inference_predict(float *prediction);
void inference_set_input(const int8_t *data);
bool inference_predict(float *prediction);
bool inference_predict_binary(float *face_prob);
