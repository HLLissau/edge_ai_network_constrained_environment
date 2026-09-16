Using device: cuda (AMD Radeon RX 7900 XTX)
ImageWoofCNN(
  (features): Sequential(
    (0): Conv2d(3, 24, kernel_size=(3, 3), stride=(1, 1), padding=(1, 1), bias=False)
    (1): BatchNorm2d(24, eps=1e-05, momentum=0.1, affine=True, track_running_stats=True)
    (2): ReLU(inplace=True)
    (3): MaxPool2d(kernel_size=2, stride=2, padding=0, dilation=1, ceil_mode=False)
    (4): DepthwiseSeparableConv(
      (depthwise): Conv2d(24, 24, kernel_size=(3, 3), stride=(1, 1), padding=(1, 1), groups=24, bias=False)
      (pointwise): Conv2d(24, 48, kernel_size=(1, 1), stride=(1, 1), bias=False)
    )
    (5): BatchNorm2d(48, eps=1e-05, momentum=0.1, affine=True, track_running_stats=True)
    (6): ReLU(inplace=True)
    (7): MaxPool2d(kernel_size=2, stride=2, padding=0, dilation=1, ceil_mode=False)
    (8): DepthwiseSeparableConv(
      (depthwise): Conv2d(48, 48, kernel_size=(3, 3), stride=(1, 1), padding=(1, 1), groups=48, bias=False)
      (pointwise): Conv2d(48, 96, kernel_size=(1, 1), stride=(1, 1), bias=False)
    )
    (9): BatchNorm2d(96, eps=1e-05, momentum=0.1, affine=True, track_running_stats=True)
    (10): ReLU(inplace=True)
    (11): DepthwiseSeparableConv(
      (depthwise): Conv2d(96, 96, kernel_size=(3, 3), stride=(1, 1), padding=(1, 1), groups=96, bias=False)
      (pointwise): Conv2d(96, 96, kernel_size=(1, 1), stride=(1, 1), bias=False)
    )
    (12): BatchNorm2d(96, eps=1e-05, momentum=0.1, affine=True, track_running_stats=True)
    (13): ReLU(inplace=True)
    (14): DepthwiseSeparableConv(
      (depthwise): Conv2d(96, 96, kernel_size=(3, 3), stride=(1, 1), padding=(1, 1), groups=96, bias=False)
      (pointwise): Conv2d(96, 96, kernel_size=(1, 1), stride=(1, 1), bias=False)
    )
    (15): BatchNorm2d(96, eps=1e-05, momentum=0.1, affine=True, track_running_stats=True)
    (16): ReLU(inplace=True)
  )
  (global_pool): AdaptiveAvgPool2d(output_size=1)
  (dropout): Dropout(p=0.3, inplace=False)
  (fc1): Linear(in_features=96, out_features=96, bias=True)
  (act1): ReLU(inplace=True)
  (fc2): Linear(in_features=96, out_features=10, bias=True)
)
Epoch 1/30 - loss: 2.2200 - accuracy: 0.1684 - val_loss: 2.2329 - val_accuracy: 0.1872
Epoch 2/30 - loss: 2.1409 - accuracy: 0.2195 - val_loss: 2.1026 - val_accuracy: 0.2458
Epoch 3/30 - loss: 2.0751 - accuracy: 0.2513 - val_loss: 2.0241 - val_accuracy: 0.2669
Epoch 4/30 - loss: 2.0013 - accuracy: 0.2768 - val_loss: 1.9197 - val_accuracy: 0.3355
Epoch 5/30 - loss: 1.9248 - accuracy: 0.3162 - val_loss: 1.9121 - val_accuracy: 0.3068
Epoch 6/30 - loss: 1.8713 - accuracy: 0.3358 - val_loss: 1.7889 - val_accuracy: 0.3455
Epoch 7/30 - loss: 1.8125 - accuracy: 0.3669 - val_loss: 1.7382 - val_accuracy: 0.4075
Epoch 8/30 - loss: 1.7733 - accuracy: 0.3866 - val_loss: 1.7200 - val_accuracy: 0.4120
Epoch 9/30 - loss: 1.7409 - accuracy: 0.3990 - val_loss: 1.9162 - val_accuracy: 0.3245
Epoch 10/30 - loss: 1.7179 - accuracy: 0.4093 - val_loss: 1.7179 - val_accuracy: 0.4252
Epoch 11/30 - loss: 1.6884 - accuracy: 0.4200 - val_loss: 1.7616 - val_accuracy: 0.4064
Epoch 12/30 - loss: 1.6811 - accuracy: 0.4224 - val_loss: 1.6085 - val_accuracy: 0.4441
Epoch 13/30 - loss: 1.6498 - accuracy: 0.4383 - val_loss: 1.7435 - val_accuracy: 0.4186
Epoch 14/30 - loss: 1.6317 - accuracy: 0.4455 - val_loss: 1.6773 - val_accuracy: 0.4275
Epoch 15/30 - loss: 1.6060 - accuracy: 0.4558 - val_loss: 1.6572 - val_accuracy: 0.4241
Epoch 16/30 - loss: 1.5818 - accuracy: 0.4643 - val_loss: 1.6189 - val_accuracy: 0.4485
Epoch 17/30 - loss: 1.5780 - accuracy: 0.4737 - val_loss: 1.5732 - val_accuracy: 0.4817
Epoch 18/30 - loss: 1.5593 - accuracy: 0.4686 - val_loss: 1.5021 - val_accuracy: 0.5017
Epoch 19/30 - loss: 1.5527 - accuracy: 0.4770 - val_loss: 1.8168 - val_accuracy: 0.3810
Epoch 20/30 - loss: 1.5368 - accuracy: 0.4855 - val_loss: 1.7016 - val_accuracy: 0.3965
Epoch 21/30 - loss: 1.5160 - accuracy: 0.4902 - val_loss: 1.5236 - val_accuracy: 0.4751
Epoch 22/30 - loss: 1.5153 - accuracy: 0.4996 - val_loss: 1.4982 - val_accuracy: 0.4994
Epoch 23/30 - loss: 1.4927 - accuracy: 0.5053 - val_loss: 1.4478 - val_accuracy: 0.5161
Epoch 24/30 - loss: 1.4802 - accuracy: 0.5151 - val_loss: 1.4815 - val_accuracy: 0.4972
Epoch 25/30 - loss: 1.4653 - accuracy: 0.5160 - val_loss: 1.7078 - val_accuracy: 0.4286
Epoch 26/30 - loss: 1.4667 - accuracy: 0.5163 - val_loss: 1.4671 - val_accuracy: 0.4994
Epoch 27/30 - loss: 1.4401 - accuracy: 0.5234 - val_loss: 1.3745 - val_accuracy: 0.5537
Epoch 28/30 - loss: 1.4276 - accuracy: 0.5325 - val_loss: 1.4429 - val_accuracy: 0.5172
Epoch 29/30 - loss: 1.4202 - accuracy: 0.5329 - val_loss: 1.3505 - val_accuracy: 0.5637
Epoch 30/30 - loss: 1.4125 - accuracy: 0.5425 - val_loss: 1.4522 - val_accuracy: 0.5305
Reserved holdout accuracy: 0.5803
DONE. Model checkpoint saved to gen/model_checkpoint.pt.
Run export_tflite.py (Linux/Docker, see README) to produce the quantized .tflite and firmware files.