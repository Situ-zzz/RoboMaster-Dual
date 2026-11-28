"""Bundle known backends without probing USB hardware during the build."""
hiddenimports = ["glob", "usb.backend.libusb0", "usb.backend.libusb1", "usb.backend.openusb"]
# The spec explicitly collects verified DLLs from packaging/windows/vendor.
# Do not call usb.core.find() or select a library from the build host's PATH.
binaries = []
