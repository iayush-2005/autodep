import requests
from PIL import Image

import local_tool


def main() -> None:
    print("Sample project for autodep demos")
    print(local_tool.describe())
    print(Image.__name__)


if __name__ == "__main__":
    main()
