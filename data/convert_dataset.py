
from pathlib import Path
import math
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


# 원본 Roboflow 클래스명 → 최종 클래스명
# 실제 데이터셋의 data.yaml을 확인한 뒤 필요한 이름을 추가할 것
CLASS_NAME_MAPPING = {
    "wheelchair_occupied": "wheelchair_occupied",
    "wheelchair_empty": "wheelchair_empty",
    "iv_pole": "iv_pole",
    "bed": "bed",
    "chair": "chair",
    "bag": "bag",
}

IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".bmp", ".webp"
}


def load_class_names(config):
    """data.yaml의 names를 리스트 형태로 통일한다."""

    names = config.get("names")

    if isinstance(names, list):
        result = names

    elif isinstance(names, dict):
        try:
            class_ids = sorted(int(key) for key in names)

            if class_ids != list(range(len(names))):
                raise ValueError(
                    "names의 클래스 ID는 0부터 연속된 숫자여야 합니다."
                )

            result = [
                names[str(class_id)] if str(class_id) in names
                else names[class_id]
                for class_id in class_ids
            ]

        except (ValueError, TypeError, KeyError):
            raise ValueError(
                "names의 클래스 ID는 0부터 연속된 숫자여야 합니다."
            )
    else:
        raise ValueError("data.yaml에 올바른 names 항목이 없습니다.")

    if not result:
        raise ValueError("원본 클래스 목록이 비어 있습니다.")

    return [str(name).strip() for name in result]


def resolve_image_dir(dataset_dir, config, split):
    """data.yaml에 기록된 이미지 폴더 경로를 찾는다."""

    split_key = "val" if split == "valid" else split
    split_path = config.get(split_key)

    if split_path is None and split == "valid":
        split_path = config.get("valid")

    if split_path is None:
        return None

    if not isinstance(split_path, str):
        raise ValueError(f"{split_key} 경로는 문자열이어야 합니다.")

    base_path = Path(config.get("path", "."))
    if not base_path.is_absolute():
        base_path = dataset_dir / base_path

    image_dir = Path(split_path)

    if not image_dir.is_absolute():
        image_dir = base_path / image_dir

    return image_dir.resolve()


def convert_label_file(
    label_path,
    output_path,
    class_mapping,
    original_class_count
):
    """YOLO 라벨의 클래스 ID를 변환하고 불필요한 객체를 제외한다."""

    converted_lines = []
    removed_count = 0

    if label_path.exists():
        with open(label_path, "r", encoding="utf-8") as file:

            for line_number, line in enumerate(file, start=1):
                values = line.strip().split()

                if not values:
                    continue

                if len(values) != 5:
                    raise ValueError(
                        f"{label_path}, {line_number}행: "
                        "YOLO 객체 탐지 라벨은 값이 5개여야 합니다."
                    )

                try:
                    old_class_id = int(values[0])
                    coordinates = [float(v) for v in values[1:]]
                except ValueError:
                    raise ValueError(
                        f"{label_path}, {line_number}행: "
                        "클래스 ID 또는 좌표가 숫자가 아닙니다."
                    )

                if not 0 <= old_class_id < original_class_count:
                    raise ValueError(
                        f"{label_path}, {line_number}행: "
                        f"잘못된 클래스 ID {old_class_id}"
                    )

                if not all(math.isfinite(v) for v in coordinates):
                    raise ValueError(
                        f"{label_path}, {line_number}행: "
                        "좌표에 유효하지 않은 숫자가 있습니다."
                    )

                x, y, width, height = coordinates

                if not (
                    0 <= x <= 1
                    and 0 <= y <= 1
                    and 0 < width <= 1
                    and 0 < height <= 1
                ):
                    raise ValueError(
                        f"{label_path}, {line_number}행: "
                        "YOLO 좌표 범위를 벗어났습니다."
                    )

                # 최종 클래스에 없는 객체는 제외
                if old_class_id not in class_mapping:
                    removed_count += 1
                    continue

                new_class_id = class_mapping[old_class_id]

                converted_lines.append(
                    " ".join(
                        [str(new_class_id)] + values[1:]
                    )
                )

    output_path.parent.mkdir(parents=True, exist_ok=True)

    output_path.write_text(
        "\n".join(converted_lines),
        encoding="utf-8"
    )

    return len(converted_lines), removed_count


def convert_dataset(dataset_dir, output_dir):
    """Roboflow YOLO 데이터셋 전체를 변환한다."""

    dataset_dir = Path(dataset_dir).resolve()
    output_dir = Path(output_dir).resolve()

    yaml_path = dataset_dir / "data.yaml"

    if not yaml_path.exists():
        raise FileNotFoundError(
            f"data.yaml을 찾을 수 없습니다: {yaml_path}"
        )

    if output_dir == dataset_dir or dataset_dir in output_dir.parents:
        raise ValueError(
            "출력 폴더는 원본 데이터셋 폴더 안에 만들 수 없습니다."
        )

    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(
            f"출력 폴더가 이미 비어 있지 않습니다: {output_dir}"
        )

    with open(yaml_path, "r", encoding="utf-8") as file:
        config = yaml.safe_load(file)

    if not isinstance(config, dict):
        raise ValueError("data.yaml 형식이 올바르지 않습니다.")

    original_names = load_class_names(config)

    # 원본 클래스 ID → 최종 클래스 ID
    class_mapping = {}

    for old_id, old_name in enumerate(original_names):
        target_name = CLASS_NAME_MAPPING.get(old_name)

        if target_name in TARGET_CLASS_TO_ID:
            class_mapping[old_id] = TARGET_CLASS_TO_ID[target_name]

    print("원본 클래스:", original_names)
    print("변환 매핑:", class_mapping)

    if not class_mapping:
        raise ValueError(
            "목표 클래스와 일치하는 원본 클래스가 없습니다."
        )

    output_dir.mkdir(parents=True, exist_ok=True)

    output_splits = {}
    total_objects = 0
    total_removed = 0

    # train / valid / test 처리
    for split in ["train", "valid", "test"]:

        image_dir = resolve_image_dir(
            dataset_dir, config, split
        )

        if image_dir is None:
            continue

        if not image_dir.exists():
            if split in ["train", "valid"]:
                raise FileNotFoundError(
                    f"{split} 이미지 폴더를 찾을 수 없습니다: "
                    f"{image_dir}"
                )
            continue

        label_dir = image_dir.parent / "labels"

        # 이미지 파일명 중복 검사
        image_stems = [
            path.stem
            for path in image_dir.iterdir()
            if path.is_file()
            and path.suffix.lower() in IMAGE_EXTENSIONS
        ]

        if len(image_stems) != len(set(image_stems)):
            raise ValueError(
                f"{split} 폴더에 파일명이 중복된 이미지가 있습니다."
            )

        # 이미지와 연결되지 않는 라벨 파일 검사

        if label_dir.exists():
            image_stems = {
                path.stem
                for path in image_dir.iterdir()
                if path.is_file()
                and path.suffix.lower() in IMAGE_EXTENSIONS
            }

            unmatched_labels = [
                path.name
                for path in label_dir.glob("*.txt")
                if path.stem not in image_stems
            ]

            if unmatched_labels:
                raise ValueError(
                    f"{split} 라벨 중 대응하는 이미지가 없습니다: "
                    f"{unmatched_labels}"
                )

        output_image_dir = output_dir / split / "images"
        output_label_dir = output_dir / split / "labels"

        output_image_dir.mkdir(parents=True, exist_ok=True)
        output_label_dir.mkdir(parents=True, exist_ok=True)

        image_count = 0
        object_count = 0
        removed_count = 0

        for image_path in sorted(image_dir.iterdir()):

            if not image_path.is_file():
                continue

            if image_path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue

            # 이미지 복사
            shutil.copy2(
                image_path,
                output_image_dir / image_path.name
            )

            # 동일한 파일명의 라벨 변환
            label_path = label_dir / f"{image_path.stem}.txt"

            converted, removed = convert_label_file(
                label_path,
                output_label_dir / f"{image_path.stem}.txt",
                class_mapping,
                len(original_names)
            )

            image_count += 1
            object_count += converted
            removed_count += removed

        if image_count == 0:
            raise ValueError(
                f"{split} 폴더에 이미지가 없습니다: {image_dir}"
            )

        output_splits[split] = f"{split}/images"

        total_objects += object_count
        total_removed += removed_count

        print(
            f"\n[{split}] "
            f"이미지 {image_count}장 / "
            f"변환 객체 {object_count}개 / "
            f"제외 객체 {removed_count}개"
        )

    if "train" not in output_splits or "valid" not in output_splits:
        raise ValueError("train과 val/valid 데이터가 모두 필요합니다.")

    # 변환된 data.yaml 생성
    output_yaml = {
        "path": str(output_dir),
        "train": output_splits["train"],
        "val": output_splits["valid"],
        "nc": len(TARGET_CLASSES),
        "names": TARGET_CLASSES
    }

    if "test" in output_splits:
        output_yaml["test"] = output_splits["test"]

    with open(
        output_dir / "data.yaml",
        "w",
        encoding="utf-8"
    ) as file:
        yaml.safe_dump(
            output_yaml,
            file,
            allow_unicode=True,
            sort_keys=False
        )

    print("\n========== 변환 완료 ==========")
    print("저장 위치:", output_dir)
    print("전체 변환 객체:", total_objects)
    print("전체 제외 객체:", total_removed)
    print("최종 클래스:", TARGET_CLASSES)


if __name__ == "__main__":
    print("YOLO 데이터셋 클래스 변환 스크립트")
    print("최종 클래스 목록:")

    for idx, name in enumerate(TARGET_CLASSES):
        print(f"{idx}: {name}")

    print("\n실제 데이터셋 준비 후 다음과 같이 실행합니다.")
    print(
        "convert_dataset("
        "'원본 데이터셋 경로', "
        "'변환 결과 경로'"
        ")"
    )
