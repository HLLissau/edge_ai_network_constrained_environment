"""Optional model checks using an existing TensorFlow/NumPy environment."""

import re
import unittest
from pathlib import Path

import numpy as np
from tensorflow.lite.python import schema_py_generated as schema
from tensorflow.lite.python.interpreter import Interpreter


COMPONENT = Path(__file__).resolve().parents[1]


class ModelContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = (COMPONENT / "models.c").read_text()
        array = re.search(
            r"const unsigned char models\[\].*?\{(.*?)\};", source, re.S
        )
        if array is None:
            raise ValueError("Embedded models[] array is missing")
        cls.model_bytes = bytes(
            int(value, 16) for value in re.findall(r"0x([0-9a-fA-F]{2})", array[1])
        )
        cls.model = schema.Model.GetRootAsModel(cls.model_bytes, 0)
        cls.graph = cls.model.Subgraphs(0)

    def test_input_and_output_contract(self):
        input_tensor = self.graph.Tensors(self.graph.Inputs(0))
        output_tensor = self.graph.Tensors(self.graph.Outputs(0))
        self.assertEqual(list(input_tensor.ShapeAsNumpy()), [1, 3, 224, 224])
        self.assertEqual(list(output_tensor.ShapeAsNumpy()), [1, 10])
        self.assertEqual(input_tensor.Type(), schema.TensorType.INT8)
        self.assertEqual(output_tensor.Type(), schema.TensorType.INT8)
        self.assertGreater(input_tensor.Quantization().Scale(0), 0)
        self.assertEqual(input_tensor.Quantization().ZeroPoint(0), -128)
        self.assertGreater(output_tensor.Quantization().Scale(0), 0)

    def test_resolver_registers_every_actual_operator(self):
        registrations = {
            "Transpose": schema.BuiltinOperator.TRANSPOSE,
            "Conv2D": schema.BuiltinOperator.CONV_2D,
            "MaxPool2D": schema.BuiltinOperator.MAX_POOL_2D,
            "DepthwiseConv2D": schema.BuiltinOperator.DEPTHWISE_CONV_2D,
            "Dequantize": schema.BuiltinOperator.DEQUANTIZE,
            "Sum": schema.BuiltinOperator.SUM,
            "Mul": schema.BuiltinOperator.MUL,
            "Quantize": schema.BuiltinOperator.QUANTIZE,
            "FullyConnected": schema.BuiltinOperator.FULLY_CONNECTED,
        }
        source = (COMPONENT / "inference.cpp").read_text()
        methods = re.findall(r"resolver\.Add(\w+)\(\)", source)
        registered = {registrations[method] for method in methods}
        required = {
            self.model.OperatorCodes(i).BuiltinCode()
            for i in range(self.model.OperatorCodesLength())
        }
        self.assertEqual(registered, required)
        capacity = re.search(r"MicroMutableOpResolver<(\d+)>", source)
        self.assertIsNotNone(capacity)
        self.assertGreaterEqual(int(capacity[1]), len(methods))

    def test_output_is_logits_not_softmax(self):
        last_operator = self.graph.Operators(self.graph.OperatorsLength() - 1)
        code = self.model.OperatorCodes(last_operator.OpcodeIndex()).BuiltinCode()
        self.assertEqual(code, schema.BuiltinOperator.FULLY_CONNECTED)
        options_table = last_operator.BuiltinOptions()
        options = schema.FullyConnectedOptions()
        options.Init(options_table.Bytes, options_table.Pos)
        self.assertEqual(options.FusedActivationFunction(), schema.ActivationFunctionType.NONE)

    def test_model_invokes_with_channels_first_input(self):
        interpreter = Interpreter(model_content=self.model_bytes, num_threads=1)
        interpreter.allocate_tensors()
        input_info = interpreter.get_input_details()[0]
        output_info = interpreter.get_output_details()[0]
        scale, zero_point = input_info["quantization"]
        for rgb in [(0, 0, 0), (255, 0, 0), (0, 255, 0), (0, 0, 255)]:
            with self.subTest(rgb=rgb):
                image = np.empty((1, 3, 224, 224), dtype=np.int8)
                for channel, value in enumerate(rgb):
                    image[:, channel, :, :] = np.clip(
                        round((value / 255) / scale) + zero_point, -128, 127
                    )
                interpreter.set_tensor(input_info["index"], image)
                interpreter.invoke()
                output = interpreter.get_tensor(output_info["index"])
                self.assertEqual(output.shape, (1, 10))
                self.assertEqual(output.dtype, np.int8)


if __name__ == "__main__":
    unittest.main()
