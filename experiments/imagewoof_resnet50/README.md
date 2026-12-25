# ImageWoof ResNet-50 Classifier

Runs ImageNet-pretrained ResNet-50 locally and restricts its output to the ten
ImageWoof dog-breed classes. It downloads the pretrained Keras weights on its
first run (about 98 MiB) and caches them in the Keras cache directory.

## Setup

From this directory, install the isolated tool dependencies:

```powershell
python -m pip install -r requirements.txt
```

## Run

```powershell
python classify.py "C:\path\to\image.jpg"
```

Use `--top` to choose how many ImageWoof predictions are included:

```powershell
python classify.py "C:\path\to\image.jpg" --top 5
```

The output includes both the original 1,000-class ImageNet probability and the
probability renormalized over only the ten ImageWoof breeds. The latter is the
tool's predicted ImageWoof class.
The ImageWoof-to-ImageNet class mapping is shared in
[`experiments/common/imagewoof_classes.py`](../common/imagewoof_classes.py).