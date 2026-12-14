"""Known-target native reads at provider and authorized catalog boundaries."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, ClassVar

from utility_mcp import registry

HAS_ACCESS = hasattr(registry, "AccessMode")
if TYPE_CHECKING or HAS_ACCESS:
    from utility_mcp.tools.independent_rw import NativeFiles, independent_tools
    from utility_mcp.tools.workspace import Workspace


class KnownTarget:
    """Time one already located line; discovery and editing are separate scenarios."""

    params: ClassVar = ["provider", "catalog"]
    param_names: ClassVar = ["boundary"]
    number = 10
    repeat = 5

    def setup(self, _boundary: str) -> None:
        """Keep fixture creation and provider registration outside the timer."""
        self.temporary = TemporaryDirectory()
        if not HAS_ACCESS:
            raise NotImplementedError(
                "Access metadata absent from benchmarked revision"
            )
        root = Path(self.temporary.name)
        (root / "data.txt").write_bytes(b"keep\r\n" * 1024)
        self.native = NativeFiles(Workspace(root))
        self.catalog = registry.Catalog(None, independent_tools(root))
        if "fs.read.native.lines" not in self.catalog.tools:
            raise NotImplementedError("Namespace absent from benchmarked revision")

    def time_read(self, boundary: str) -> None:
        """Verify one known line while measuring real provider work."""
        if boundary == "provider":
            result = self.native.read_lines("data.txt", 1, 1)
        else:
            result = self.catalog.execute(
                "fs.read.native.lines",
                {"path": "data.txt", "start": 1, "end": 1},
                access=registry.AccessMode.READ,
            )
        if result["source"] != "keep\r\n":
            raise AssertionError("wrong source bytes")

    def teardown(self, _boundary: str) -> None:
        """Release the private fixture."""
        self.temporary.cleanup()
