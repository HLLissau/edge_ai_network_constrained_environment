# JPEG AI feasibility on the ESP32-S3 Sense

**Assessment date:** 17 November 2026

**Target:** Seeed Studio XIAO ESP32-S3 Sense

**Project image:** 224 × 224 RGB565

## Summary

JPEG AI (ISO/IEC 6048 / ITU-T T.840) is a learned image-coding standard. Its complete encoder is not a drop-in neural model: it includes learned analysis and hyperprior networks, probability modelling, quantization, entropy coding, and standard bitstream generation.

Running the JPEG AI reference encoder essentially unchanged on the ESP32-S3 is not a practical approach. A specialized, standards-compatible encoder is not ruled out, but would require significant implementation and optimization work. Its performance and resource fit on this board have not been demonstrated.

Recommended next step: benchmark JPEG AI on a laptop using the project's actual 224 × 224 frames before attempting an embedded implementation. **This has since been done** (see [Laptop benchmark](#laptop-benchmark)).

## Project and board context

- The active LoRa experiment captures a 240 × 240 RGB565 camera image, crops it to 224 × 224, and uses software `jpge` through `fmt2jpg_cb` for JPEG encoding. See `firmware/edge/apps/lora_experiment/components/lora_exp_camera/camera.cpp` and `include/camera.h`.
- A 224 × 224 RGB565 frame occupies 100,352 bytes before compression.
- The XIAO ESP32-S3 Sense has an ESP32-S3 with two Xtensa LX7 cores (up to 240 MHz), 8 MB PSRAM, and 8 MB flash, according to [Seeed's XIAO ESP32-S3 specifications](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/).
- The current ImageWoof inference application reserves a 3 MiB PSRAM tensor arena. See `firmware/edge/apps/lora_experiment/components/lora_exp_inference/inference.cpp`.

## Encoder compute

The [JPEG AI implementation and mobile deployment presentation](https://ds.jpeg.org/documents/jpegai/wg1n101379-110-COM-JPEG_AI_From_Paper_to_Practice%E2%80%93Standardization_and_Mobile_Implementation.pdf), page 130, reports analysis-transform complexity of 33 kMAC/pixel for Encoder 0 and 163 kMAC/pixel for Encoder 1.

At 224 × 224 (50,176 pixels), those figures imply approximately:

| Analysis transform | Approximate MACs per image |
|---|---:|
| Encoder 0 | 1.66 billion |
| Encoder 1 | 8.18 billion |

These are analysis-transform figures, **not complete encoder cost**. Hyperprior processing, probability modelling, entropy coding, and optional optimization add work. Image padding and tiling can also affect the measured cost. They indicate a significant compute burden but do not establish an encoding time on this board.

The reference encoder uses a PyTorch-based desktop software stack. A smartphone decoding demonstration is not evidence that the encoder runs efficiently on an ESP32-S3.

## Activation memory

The reference base analysis transform has an early 128-channel feature map at approximately 112 × 112 spatial resolution for a 224 × 224 input. One such tensor alone requires approximately:

| Activation representation | Memory for one tensor |
|---|---:|
| FP32 | 6.13 MiB |
| INT8 | 1.53 MiB |

The FP32 tensor already exceeds the board's 8 MB PSRAM when combined with the existing 3 MiB inference arena, before codec weights, other live activations, camera buffers, and runtime overhead. INT8 reduces this tensor's footprint, but is not a complete codec memory estimate. Tiling, activation reuse, and quantization could reduce peak usage and need to be evaluated together.

## Profiles and interoperability

The reference [Simple profile configuration](https://gitlab.com/wg1/jpeg-ai/jpeg-ai-reference-software/-/blob/main/cfg/profiles/simple.json) uses the base encoder and a simple synthesis transform. “Simple” therefore refers to a decoder operating point, not a lightweight encoder.

A custom encoder might be engineered for constrained hardware, but JPEG AI is a normative format. The output must still conform and decode with a standard decoder; a small learned codec of one's own design is not automatically JPEG AI.

## Feasibility assessment

| Approach | Assessment |
|---|---|
| Run the JPEG AI reference encoder unchanged on the board | Not practical |
| Build a specialized, standards-compatible encoder | Research possibility; fit and speed unproven |
| Build a smaller custom learned codec | A more plausible experiment, but it would not automatically be JPEG AI |

This assessment is based on standard documentation, reference-software architecture, board specifications, and repository configuration. No JPEG AI encoder has been built or benchmarked on the target board.

## Laptop benchmark

A previous 100-frame proof-of-concept compared desktop-emulated edge inference, jpge and JPEG AI (Simple profile, CPU, Docker). The current [`experiments/4_Jpeg_AI_Compression_VS_Accuracy_Laptop`](../4_Jpeg_AI_Compression_VS_Accuracy_Laptop/README.md) runs JPEG AI and laptop inference only; compare its output with Experiment 3 separately. In the previous run, with the cloud ResNet-50:

- At the same number of bytes per image, JPEG AI is not significantly different from jpge down to about 3.4 KB (jpge q15) and is better below that (paired p = 0.049 at 2.7 KB, under 0.01 from 2.3 KB). At about 1.8 KB it kept 90 % accuracy where jpge kept 27 %, with 3.6 to 7.6 dB higher PSNR.
- JPEG AI continues below jpge's floor of about 1.6 KB: 76 % at 1.0 KB and 72 % at 565 B.
- On the CPU of a 16-core laptop the encoder took 1.3 to 1.7 s per frame (about 1 core each) and the decoder 0.14 to 0.22 s. This does not say how fast it would run on the ESP32-S3; it only confirms that the codec works at 224 × 224 and how many bytes it saves.
- Sending the 27 B on-device result needs at least 40× less LoRa airtime than any size-matched JPEG AI image, and the MobileNet edge models were not significantly less accurate than those (p ≥ 0.37), so JPEG AI does not displace on-device inference for this task; it lowers the bytes needed when the image must be sent.

These are 100 images and the on-device arm was emulated on the desktop, not run on the board. The historical output remains in the git-ignored `output/poc_100` directory if retained locally.

## Suggested evaluation

Steps 1, 2 and 5 are covered by the laptop benchmark above (for step 5 only the transmit side, not an encode-plus-transmit total, because the encoder cannot run on the board).

1. Encode representative 224 × 224 project frames with the JPEG AI reference software on a laptop.
2. Compare against the project's existing software-JPEG encoder at matched image quality, measuring bitstream size and ImageWoof accuracy.
3. Before embedded work, estimate the complete codec's weights, peak live activations, scratch space, and operation support for the chosen profile and quantization.
4. If that budget is plausible, prototype on the ESP32-S3. Verify output with the standard reference decoder and measure peak RAM, encode latency, and energy.
5. For the LoRa use case, compare total encode-plus-transmit cost, not compressed size alone.

## References

- [JPEG AI overview and standard scope](https://jpeg.org/jpegai/)
- [JPEG AI reference software](https://gitlab.com/wg1/jpeg-ai/jpeg-ai-reference-software)
- [JPEG AI software architecture: neural-network components](https://gitlab.com/wg1/jpeg-ai/jpeg-ai-reference-software/-/blob/main/docs/architecture/08-neural-network-components.md)
- [JPEG AI Simple profile configuration](https://gitlab.com/wg1/jpeg-ai/jpeg-ai-reference-software/-/blob/main/cfg/profiles/simple.json)
- [JPEG AI mobile implementation presentation, page 130](https://ds.jpeg.org/documents/jpegai/wg1n101379-110-COM-JPEG_AI_From_Paper_to_Practice%E2%80%93Standardization_and_Mobile_Implementation.pdf#page=130)
- [Seeed XIAO ESP32-S3 specifications](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/)
