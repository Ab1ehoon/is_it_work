
from pathlib import Path
import shutil
import yaml


# 최종 사용할 클래스와 ID 순서
TARGET_CLASSES = [
    "wheelchair_occupied",
    "wheelchair_empty",
    "iv_pole",
    "bed",
    "chair",
    "bag"
]

TARGET_CLASS_TO_ID = {
    name: idx for idx, name in enumerate(TARGET_CLASSES)
}

# 원본 클래스명 → 최종 클래스명
# 실제 Roboflow 데이터셋의 클래스명을 확인한 후 추가
CLASS_NAME_MAPPING = {
    "wheelchair_occupied": "wheelchair_occupied",
    "wheelchair_empty": "wheelchair_empty",
    "iv_pole": "iv_pole",
    "bed": "bed",
    "chair": "chair",
    "bag": "bag",
}


def convert_label_file(label_path, output_path, class_mapping):
    """YOLO 라벨의 클래스 ID를 변환하고 불필요한 객체를 제외한다."""

    converted_lines = []

    if label_path.exists():
        with open(label_path, "r", encoding="utf-8") as file:
            for line in file:
                values = line.strip().split()

                if len(values) != 5:
                    continue

                try:
                    old_class_id = int(values[0])
                except ValueError:
                    continue

                if old_class_id not in class_mapping:
                    continue

                new_class_id = class_mapping[old_class_id]

                converted_lines.append(
                    " ".join([str(new_class_id)] + values[1:])
                )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        "\n".join(converted_lines),
        encoding="utf-8"
    )


def convert_dataset(dataset_dir, output_dir):
    """Roboflow YOLO 데이터셋 전체를 변환한다."""

    dataset_dir = Path(dataset_dir)
    output_dir = Path(output_dir)

    yaml_path = dataset_dir / "data.yaml"

    if not yaml_path.exists():
        raise FileNotFoundError(f"data.yaml을 찾을 수 없습니다: {yaml_path}")

    with open(yaml_path, "r", encoding="utf-8") as file:
        config = yaml.safe_load(file)

    names = config["names"]

    if isinstance(names, list):
        original_names = names
    else:
        original_names = [
            names[i] for i in range(len(names))
        ]

    # 원본 클래스 ID → 최종 클래스 ID
    class_mapping = {}

    for old_id, old_name in enumerate(original_names):
        target_name = CLASS_NAME_MAPPING.get(old_name)

        if target_name in TARGET_CLASS_TO_ID:
            class_mapping[old_id] = TARGET_CLASS_TO_ID[target_name]

    print("원본 클래스:", original_names)
    print("변환 매핑:", class_mapping)

    if not class_mapping:
        raise ValueError("목표 클래스와 일치하는 원본 클래스가 없습니다.")

    # train / valid / test 처리
    for split in ["train", "valid", "test"]:
        image_dir = dataset_dir / split / "images"
        label_dir = dataset_dir / split / "labels"

        if not image_dir.exists():
            continue

        for image_path in image_dir.iterdir():
            if not image_path.is_file():
                continue

            # 이미지 복사
            output_image = output_dir / split / "images" / image_path.name
            output_image.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(image_path, output_image)

            # 같은 이름의 라벨 변환
            label_path = label_dir / f"{image_path.stem}.txt"
            output_label = output_dir / split / "labels" / f"{image_path.stem}.txt"

            convert_label_file(
                label_path,
                output_label,
                class_mapping
            )

    # 변환된 data.yaml 생성
    output_yaml = {
        "path": str(output_dir.resolve()),
        "train": "train/images",
        "val": "valid/images",
        "test": "test/images",
        "nc": len(TARGET_CLASSES),
        "names": TARGET_CLASSES
    }

    with open(output_dir / "data.yaml", "w", encoding="utf-8") as file:
        yaml.safe_dump(
            output_yaml,
            file,
            allow_unicode=True,
            sort_keys=False
        )

    print("\n데이터셋 변환 완료!")
    print("저장 위치:", output_dir)


if __name__ == "__main__":
    print("YOLO 데이터셋 클래스 변환 스크립트")
    print("최종 클래스 목록:")

    for idx, name in enumerate(TARGET_CLASSES):
        print(f"{idx}: {name}")

    print("\nRoboflow 데이터셋이 준비되면")
    print("convert_dataset('원본폴더', '출력폴더')로 실행합니다.")
