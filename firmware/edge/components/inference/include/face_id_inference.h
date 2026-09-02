#pragma once

bool face_id_init();
int8_t *face_id_put_features(const float *features);
bool face_id_predict(float *prediction);
void face_id_set_input(const int8_t *data);
bool face_id_predict(float *prediction);
bool face_id_predict_binary(float *face_prob);
void evaluate_face_id(float *face_id_score, char *id_msg);
const char *face_id_class_name(int class_index);