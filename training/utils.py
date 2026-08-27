import os
import matplotlib.pyplot as plt
import seaborn as sns

GENERATED_IMAGES_DIR = "../Documentation/GeneratedImages"



def write_model_h_file(path: str, defines: dict, declarations: list[str]):
    # Ensure that the folder exists
    os.makedirs(os.path.dirname(path), exist_ok=True)

    # Write header file
    with open(path, "w") as h_file:
        h_file.write("#ifndef MODELS_H\n")
        h_file.write("#define MODELS_H\n")
        h_file.write("\n")
        for key, value in defines.items():
            h_file.write(f'#define {key} {value}\n')
        h_file.write("\n")
        for declaration in declarations:
            h_file.write(f'{declaration}\n')
        h_file.write("\n")
        h_file.write("extern const unsigned char models[];\n")
        h_file.write("extern const unsigned char models2[];\n")
        
        h_file.write("\n")
        h_file.write("#endif\n")


def write_models_c_file(path: str, tflite_model,name,tflite_model2,name2):
    # Ensure that the folder exists
    os.makedirs(os.path.dirname(path), exist_ok=True)

    # Write source file
    with open(path, "w") as c_file:
        c_file.write(f"const unsigned char {name}[] = \n" +"{" )
        for i, byte in enumerate(tflite_model):
            c_file.write(f"0x{byte:02x}, ")
            if (i + 1) % 12 == 0:
                c_file.write("\n")
        c_file.write("\n};\n")
        c_file.write(f"const unsigned char {name2}[] = \n" + "{")
        for i, byte in enumerate(tflite_model2):
            c_file.write(f"0x{byte:02x}, ")
            if (i + 1) % 12 == 0:
                c_file.write("\n")
        c_file.write("\n};\n")
        
import matplotlib.pyplot as plt
import os

def inspect_data(x_train, y_train, number, class_names=None, save_path=None):
    label = int(y_train[number])
    label_name = class_names[label] if class_names else label
    print(f"y_train: {label} ({label_name})")

    img = x_train[number].squeeze()

    plt.figure()
    plt.imshow(img, cmap='gray')
    plt.title(f"Training Image: {label_name}")
    plt.axis('off')

    # Save if path is provided
    if save_path:
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        plt.savefig(save_path, bbox_inches='tight', pad_inches=0)
        print(f"Saved image to: {save_path}")

    plt.show(block=False)
    plt.close()
    
def plot_confusion_matrix(cm, class_names, title="Confusion Matrix"):
    os.makedirs(GENERATED_IMAGES_DIR, exist_ok=True)
    plt.figure()
    sns.heatmap(cm, annot=True, fmt='d', xticklabels=class_names, yticklabels=class_names)
    plt.xlabel("Predicted")
    plt.ylabel("Actual")
    plt.title(title)
    plt.tight_layout()
    plt.savefig(f"{GENERATED_IMAGES_DIR}/{title.replace(' ', '_')}.png")
    plt.show()