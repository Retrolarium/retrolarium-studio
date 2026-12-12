"""Build the macos-amd64 package through the pinned Longreach LLVM image."""

from posix_host import main

if __name__ == "__main__":
    raise SystemExit(main("macos-amd64"))
