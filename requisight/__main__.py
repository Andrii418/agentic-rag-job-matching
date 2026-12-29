import uvicorn


def main() -> None:
    uvicorn.run("requisight.app:app", host="127.0.0.1", port=8400)


if __name__ == "__main__":
    main()
