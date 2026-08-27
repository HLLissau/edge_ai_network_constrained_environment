from xml.parsers.expat import model

import tensorflow as tf
import numpy as np
from utils import write_model_h_file,  write_models_c_file

GEN_DIR = "gen/"



def export_model2_to_tflite(
    model1,
    model2,
    x_train1,
    x_train2,
    name="model",
    c_path=None,
    h_path=None
):
    print(f"\nConverting {name} to TensorFlow Lite...")

    converter = tf.lite.TFLiteConverter.from_keras_model(model1)
    converter2 = tf.lite.TFLiteConverter.from_keras_model(model2)
    converter.experimental_new_quantizer = True
    converter2.experimental_new_quantizer = True
        
    def representative_dataset1():
        for i in range(min(100, len(x_train1))):
            yield [np.array(x_train1[i:i+1], dtype=np.float32)]

    def representative_dataset2():
        for i in range(min(100, len(x_train2))):
            yield [np.array(x_train2[i:i+1], dtype=np.float32)]
    #Model1
    converter.optimizations = [tf.lite.Optimize.DEFAULT]
    converter.representative_dataset = representative_dataset1

    converter.target_spec.supported_ops = [
        tf.lite.OpsSet.TFLITE_BUILTINS_INT8
    ]

    converter.inference_input_type = tf.int8
    converter.inference_output_type = tf.int8

    tflite_model = converter.convert()
    
    #Model2
    converter2.optimizations = [tf.lite.Optimize.DEFAULT]
    converter2.representative_dataset = representative_dataset2

    converter2.target_spec.supported_ops = [
        tf.lite.OpsSet.TFLITE_BUILTINS_INT8
    ]

    converter2.inference_input_type = tf.int8
    converter2.inference_output_type = tf.int8

    tflite_model2 = converter2.convert()


    # ----------------------------
    # Save TFLITE
    # ----------------------------
    tflite_path = f"{GEN_DIR}{name}.tflite"
    with open(tflite_path, "wb") as f:
        f.write(tflite_model)

    print(f"Saved: {tflite_path}")
    
    tflite_path = f"{GEN_DIR}{name + '_2'}.tflite"
    with open(tflite_path, "wb") as f:
        f.write(tflite_model2)

    print(f"Saved: {tflite_path}")
    

    # ----------------------------
    # ESP32 EXPORT (ONLY if paths provided)
    # ----------------------------
    if c_path and h_path:
        input_shape1 = model1.input_shape
        output_shape1 = model1.output_shape
        input_shape2 = model2.input_shape
        output_shape2 = model2.output_shape

        defines = {
            "MODEL_NAME": name,
            "MODEL_NAME2": name + "2",
            
            "IMAGE_NORMALIZATION": "0_1",

            # input shape (batch excluded)
            "IMAGE_WIDTH": input_shape1[2],
            "IMAGE_HEIGHT": input_shape1[1],
            "IMAGE_CHANNELS": input_shape1[3],
            # input shape2 (batch excluded)
            "IMAGE_WIDTH2": input_shape2[2],
            "IMAGE_HEIGHT2": input_shape2[1],
            "IMAGE_CHANNELS2": input_shape2[3],

            # output classes (safe)
            "NUM_CLASSES": output_shape1[-1],
            "NUM_CLASSES2": output_shape2[-1],
        }
        write_model_h_file(h_path, defines, [])
        write_models_c_file(c_path, tflite_model, name, tflite_model2, name + "2")

        print(f"ESP32 export written: {c_path}, {h_path}")
    return tflite_model