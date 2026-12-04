"""
Repository scanner: extracts files, parses imports, classifies modules.
Supports .ts, .tsx, .js, .jsx, .py files.
Never executes uploaded code.

Upload limits (all configurable via environment variables):
  PATCHPILOT_MAX_UPLOAD_BODY       - raw HTTP body before ZIP parsing (bytes, default 50 MB)
  PATCHPILOT_MAX_ARCHIVE_SIZE      - compressed ZIP size (bytes, default 100 MB)
  PATCHPILOT_MAX_TOTAL_UNCOMPRESSED- sum of all uncompressed entry sizes (bytes, default 500 MB)
  PATCHPILOT_MAX_FILE_SIZE         - single uncompressed file (bytes, default 2 MB)
  PATCHPILOT_MAX_FILE_COUNT        - source files after exclusion (count, default 2000)
  PATCHPILOT_MAX_ZIP_ENTRIES       - raw ZIP directory entries before filtering (count, default 50000)
  PATCHPILOT_MAX_COMPRESSION_RATIO - compressed/uncompressed ratio per entry (default 100)
"""
from __future__ import annotations

import ast
import json
import os
import re
import zipfile
import io
import logging
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from ..models.schemas import FileInfo, FileType, ModuleCategory

logger = logging.getLogger(__name__)

# Directories to always exclude
EXCLUDED_DIRS: Set[str] = {
    "node_modules", ".git", "dist", "build", ".venv", "__pycache__",
    "vendor", "coverage", ".next", ".nuxt", "out", ".cache", "tmp",
    ".idea", ".vscode",
}

# ---------------------------------------------------------------------------
# Upload limits — read from environment variables with safe defaults.
# All integer env vars are clamped to their documented minimum so that a
# misconfigured environment cannot accidentally open the door to abuse.
# ---------------------------------------------------------------------------

def _int_env(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(minimum, int(os.environ.get(name, default)))
    except (ValueError, TypeError):
        return default


MAX_UPLOAD_BODY: int        = _int_env("PATCHPILOT_MAX_UPLOAD_BODY",        50  * 1024 * 1024, 1024)
MAX_ARCHIVE_SIZE: int       = _int_env("PATCHPILOT_MAX_ARCHIVE_SIZE",       100 * 1024 * 1024, 1024)
MAX_TOTAL_UNCOMPRESSED: int = _int_env("PATCHPILOT_MAX_TOTAL_UNCOMPRESSED", 500 * 1024 * 1024, 1024)
MAX_FILE_SIZE: int          = _int_env("PATCHPILOT_MAX_FILE_SIZE",          2   * 1024 * 1024, 1024)
MAX_FILE_COUNT: int         = _int_env("PATCHPILOT_MAX_FILE_COUNT",         2000,               1)
MAX_ZIP_ENTRIES: int        = _int_env("PATCHPILOT_MAX_ZIP_ENTRIES",        50_000,             1)
MAX_COMPRESSION_RATIO: int  = _int_env("PATCHPILOT_MAX_COMPRESSION_RATIO",  100,                2)


# ---- TypeScript/JavaScript import extraction (regex-based, safe) ----

TS_IMPORT_RE = re.compile(
    r"""(?:^|\n)\s*(?:import|export)\s+(?:type\s+)?(?:[^'"]*?\s+from\s+|)['"]([^'"]+)['"]""",
    re.MULTILINE,
)
TS_DYNAMIC_IMPORT_RE = re.compile(r"""import\s*\(\s*['"]([^'"]+)['"]\s*\)""")
TS_REQUIRE_RE = re.compile(r"""require\s*\(\s*['"]([^'"]+)['"]\s*\)""")
TS_EXPORT_DECL_RE = re.compile(
    r"""export\s+(?:default\s+)?(?:class|function|const|let|var|interface|type|enum)\s+(\w+)""",
    re.MULTILINE,
)
TS_EXPORT_DEFAULT_RE = re.compile(r"""export\s+default\s+(\w+)""", re.MULTILINE)


def extract_ts_imports(source: str) -> List[str]:
    found: List[str] = []
    for m in TS_IMPORT_RE.finditer(source):
        found.append(m.group(1))
    for m in TS_DYNAMIC_IMPORT_RE.finditer(source):
        found.append(m.group(1))
    for m in TS_REQUIRE_RE.finditer(source):
        found.append(m.group(1))
    return list(dict.fromkeys(found))  # deduplicate, preserve order


def extract_ts_exports(source: str) -> List[str]:
    found: List[str] = []
    for m in TS_EXPORT_DECL_RE.finditer(source):
        found.append(m.group(1))
    for m in TS_EXPORT_DEFAULT_RE.finditer(source):
        s = m.group(1)
        if s not in found:
            found.append(s)
    return found


# ---- Python import extraction (AST-based, never executes code) ----

def extract_py_imports(source: str) -> List[str]:
    """Extract import paths from Python source using AST (read-only)."""
    imports: List[str] = []
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError:
        return imports
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                prefix = "." * (node.level or 0)
                imports.append(prefix + node.module)
            elif node.level:
                imports.append("." * node.level)
    return list(dict.fromkeys(imports))


def extract_py_exports(source: str) -> List[str]:
    """Extract top-level class and function names as exports."""
    exports: List[str] = []
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError:
        return exports
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            exports.append(node.name)
    # Respect __all__ if present
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    if isinstance(node.value, ast.List):
                        for elt in node.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                if elt.value not in exports:
                                    exports.append(elt.value)
    return exports


# ---- File type and category classification ----

EXTENSION_TO_TYPE: Dict[str, FileType] = {
    ".ts": FileType.typescript,
    ".tsx": FileType.tsx,
    ".js": FileType.javascript,
    ".jsx": FileType.jsx,
    ".py": FileType.python,
}

# Test detection: explicit naming patterns on the FILENAME, plus known
# test DIRECTORY names (checked on path segments). Applied with highest
# priority so a test file is never misclassified.
TEST_FILENAME_RE = re.compile(
    r"(^test_|_test\.|\.test\.|\.spec\.|^spec_|_spec\.|spec\.py$)",
    re.IGNORECASE,
)
TEST_DIR_NAMES = {"tests", "test", "__tests__", "__test__", "spec", "specs"}

# Hook detection: applies ONLY to the bare filename (not combined with
# path), and only for TS/TSX/JS/JSX files. The ^use[A-Z] prefix with a
# word boundary prevents "UserRepository" / "userInput" false positives.
HOOK_FILENAME_RE = re.compile(r"^use[A-Z]\w*\.tsx?$")

# Component detection: filename-level strong signals only. Bare fragments
# such as "list" or "input" as substrings of longer words must NOT match.
COMPONENT_FILENAME_RE = re.compile(
    r"^(Component|App|Page|View|Screen|Widget|Card|Modal|Dialog|Form|Button|"
    r"Input|Table|List|Panel|Layout|Header|Footer|Sidebar|Nav|Menu)\b",
)
COMPONENT_PATH_RE = re.compile(r"/(components?|pages|views|screens|ui)/")

# Directory-segment based classification. These check whole path segments,
# not substrings, so "listService.ts" cannot match via the "list" fragment.
SERVICE_DIR_RE = re.compile(r"/(services?|providers?)/")
REPO_DIR_RE = re.compile(r"/(repositories?|repo|stores?|dao)/")
MODEL_DIR_RE = re.compile(r"/(models?|schemas?|entities?|dtos?|interfaces?)/")
CONTROLLER_DIR_RE = re.compile(r"/(controllers?|handlers?|middleware|resolvers?)/")
API_DIR_RE = re.compile(r"/(api|endpoints?|routes?|routers?)/")
DATA_DIR_RE = re.compile(r"/(databases?|db|migrations?|seeds?|fixtures?)/")
UTIL_DIR_RE = re.compile(r"/(utils?|helpers?|shared|lib|common)/")
HOOK_DIR_RE = re.compile(r"/hooks?/")

# Filename suffix signals (checked as true suffixes before the extension).
# Case-insensitive: "utils" and "Utils" both match, but the tokens are long
# enough that accidental matches inside other words are not possible since
# they are anchored at the end of the stem.
SERVICE_SUFFIX_RE = re.compile(r"(Service|Provider|Manager|Processor)$", re.IGNORECASE)
REPO_SUFFIX_RE = re.compile(r"(Repository|Repo|Store|Dao|Storage)$", re.IGNORECASE)
CONTROLLER_SUFFIX_RE = re.compile(r"(Controller|Middleware|Resolver|Dispatcher)$", re.IGNORECASE)
API_SUFFIX_RE = re.compile(r"(Client|Endpoint|Router|Fetcher)$", re.IGNORECASE)
MODEL_SUFFIX_RE = re.compile(r"(Model|Schema|Entity|Dto)$", re.IGNORECASE)
UTIL_SUFFIX_RE = re.compile(r"(Util|Utils|Helper|Helpers|Formatter|Parser|Converter|Config|Constants?)$", re.IGNORECASE)
DATA_SUFFIX_RE = re.compile(r"(Database|Migration|Seed|Fixture)$", re.IGNORECASE)

ENTRY_FILES = {"main.ts", "main.tsx", "main.js", "index.ts", "index.tsx",
               "app.ts", "app.tsx", "app.js", "main.py", "run.py", "server.py",
               "index.js", "conftest.py"}


def _name_stem(name: str) -> str:
    """Filename without extension, preserving the original case."""
    idx = name.rfind(".")
    return name[:idx] if idx > 0 else name


def _path_segments(path: str) -> List[str]:
    """Return non-empty, normalised path segments."""
    return [seg for seg in path.replace("\\", "/").split("/") if seg]


def _has_segment(segments: List[str], names: Set[str]) -> bool:
    return any(seg.lower() in names for seg in segments)


def classify_category(name: str, path: str) -> ModuleCategory:
    """
    Classify a module into a category using a deterministic priority chain.

    Priority (highest wins):
      1. Test context: file in a known test directory, or explicit test naming.
      2. Entry point: known entry filenames.
      3. Extension context: .tsx/.jsx default to Component; .py skips all
         TS-oriented heuristics (hooks/components).
      4. Strong filename patterns: hook prefix (^use[A-Z] on the bare
         filename), component prefix, applied only when the extension matches.
      5. Directory-segment patterns: services/, repositories/, models/, etc.
      6. Filename-suffix patterns: ...Service, ...Repository, ...Controller.
      7. Fallback: Unknown.
    """
    stem = _name_stem(name)
    ext = name[name.rfind("."):] if "." in name else ""
    ext_lower = ext.lower()
    is_python = ext_lower == ".py"
    segments = _path_segments(path)
    path_norm = "/" + "/".join(segments) + "/" if segments else "/"

    # 1. Test context — highest priority for both languages
    if TEST_FILENAME_RE.search(name) or _has_segment(segments, TEST_DIR_NAMES):
        return ModuleCategory.test

    # 2. Entry point
    if name.lower() in ENTRY_FILES:
        return ModuleCategory.entry

    # 3-4. TS-only heuristics: hooks and components
    if not is_python:
        if HOOK_FILENAME_RE.match(name) or HOOK_DIR_RE.search(path_norm):
            return ModuleCategory.hook
        if (COMPONENT_FILENAME_RE.match(name)
                or COMPONENT_PATH_RE.search(path_norm)
                or ext_lower in (".tsx", ".jsx")):
            return ModuleCategory.component

    # 5. Directory-segment classification (all languages)
    if SERVICE_DIR_RE.search(path_norm):
        return ModuleCategory.service
    if REPO_DIR_RE.search(path_norm):
        return ModuleCategory.repository
    if CONTROLLER_DIR_RE.search(path_norm):
        return ModuleCategory.controller
    if MODEL_DIR_RE.search(path_norm):
        return ModuleCategory.model
    if API_DIR_RE.search(path_norm):
        return ModuleCategory.api
    if DATA_DIR_RE.search(path_norm):
        return ModuleCategory.data
    if UTIL_DIR_RE.search(path_norm):
        return ModuleCategory.utility

    # 6. Filename-suffix classification (strong suffixes only)
    # TypeScript interface convention: I-Prefixed names (IUserService,
    # IApiClient) are interfaces/types, not services or clients.
    if (not is_python and len(stem) > 1 and stem[0] == "I"
            and stem[1].isupper()):
        return ModuleCategory.model
    if SERVICE_SUFFIX_RE.search(stem):
        return ModuleCategory.service
    if REPO_SUFFIX_RE.search(stem):
        return ModuleCategory.repository
    if CONTROLLER_SUFFIX_RE.search(stem):
        return ModuleCategory.controller
    if API_SUFFIX_RE.search(stem):
        return ModuleCategory.api
    if MODEL_SUFFIX_RE.search(stem):
        return ModuleCategory.model
    if DATA_SUFFIX_RE.search(stem):
        return ModuleCategory.data
    if UTIL_SUFFIX_RE.search(stem):
        return ModuleCategory.utility

    # 7. Fallback
    return ModuleCategory.unknown


# ---- TypeScript path alias resolution ----

def load_ts_path_aliases(
    raw_sources: Dict[str, str],
) -> Dict[str, str]:
    """
    Read tsconfig.json from the scanned source map and return a mapping of
    alias prefix -> resolved prefix relative to the repo root.

    For example, {"@/*": ["src/*"]} in compilerOptions.paths with
    baseUrl "." produces {"@/": "src/"}.

    Returns an empty dict if tsconfig.json is absent, invalid JSON, or has
    no usable path mappings.  Never raises.
    """
    aliases: Dict[str, str] = {}
    tsconfig_content: Optional[str] = None

    # Accept tsconfig.json at any depth; prefer the shallowest one
    candidates = sorted(
        (p for p in raw_sources if Path(p).name == "tsconfig.json"),
        key=lambda p: p.count("/"),
    )
    if not candidates:
        return aliases

    tsconfig_content = raw_sources[candidates[0]]
    tsconfig_dir = str(Path(candidates[0]).parent).replace("\\", "/")
    if tsconfig_dir == ".":
        tsconfig_dir = ""

    try:
        config = json.loads(tsconfig_content)
    except (json.JSONDecodeError, ValueError):
        logger.warning("tsconfig.json is not valid JSON — skipping alias resolution")
        return aliases

    compiler_options = config.get("compilerOptions", {})
    if not isinstance(compiler_options, dict):
        return aliases

    base_url = compiler_options.get("baseUrl", ".")
    if not isinstance(base_url, str):
        base_url = "."

    # Resolve baseUrl relative to tsconfig location
    if tsconfig_dir:
        base_prefix = tsconfig_dir.rstrip("/") + "/" + base_url.strip("./")
    else:
        base_prefix = base_url.strip("./")
    # Normalize: remove trailing slash, then add one
    base_prefix = base_prefix.strip("/")
    if base_prefix:
        base_prefix = base_prefix + "/"
    # base_prefix is e.g. "src/" or "" when baseUrl points to repo root

    paths = compiler_options.get("paths", {})
    if not isinstance(paths, dict):
        return aliases

    for alias_pattern, targets in paths.items():
        if not isinstance(alias_pattern, str):
            continue
        if not isinstance(targets, list) or not targets:
            continue
        first_target = targets[0]
        if not isinstance(first_target, str):
            continue

        # Strip the glob wildcard suffix (*) to get the prefix
        alias_prefix = alias_pattern.rstrip("*")  # e.g. "@/" from "@/*"
        target_prefix = first_target.rstrip("*")   # e.g. "src/" from "src/*"

        # Resolve target relative to baseUrl
        if not Path(target_prefix).is_absolute():
            resolved_target = (base_prefix + target_prefix).replace("//", "/")
        else:
            resolved_target = target_prefix

        # Normalise separators
        alias_prefix = alias_prefix.replace("\\", "/")
        resolved_target = resolved_target.replace("\\", "/")

        if alias_prefix:
            aliases[alias_prefix] = resolved_target

    return aliases


def load_ts_path_aliases_from_file(tsconfig_path: str) -> Dict[str, str]:
    """
    Read tsconfig.json from a filesystem path and return alias mappings.
    Used by scan_directory().  Never raises.
    """
    aliases: Dict[str, str] = {}
    try:
        with open(tsconfig_path, encoding="utf-8", errors="replace") as fh:
            content = fh.read()
    except OSError:
        return aliases

    tsconfig_dir = str(Path(tsconfig_path).parent).replace("\\", "/")

    try:
        config = json.loads(content)
    except (json.JSONDecodeError, ValueError):
        logger.warning("tsconfig.json is not valid JSON — skipping alias resolution")
        return aliases

    compiler_options = config.get("compilerOptions", {})
    if not isinstance(compiler_options, dict):
        return aliases

    base_url = compiler_options.get("baseUrl", ".")
    if not isinstance(base_url, str):
        base_url = "."

    if tsconfig_dir:
        base_prefix = tsconfig_dir.rstrip("/") + "/" + base_url.strip("./")
    else:
        base_prefix = base_url.strip("./")
    base_prefix = base_prefix.strip("/")
    if base_prefix:
        base_prefix = base_prefix + "/"

    paths = compiler_options.get("paths", {})
    if not isinstance(paths, dict):
        return aliases

    for alias_pattern, targets in paths.items():
        if not isinstance(alias_pattern, str):
            continue
        if not isinstance(targets, list) or not targets:
            continue
        first_target = targets[0]
        if not isinstance(first_target, str):
            continue

        alias_prefix = alias_pattern.rstrip("*")
        target_prefix = first_target.rstrip("*")

        if not Path(target_prefix).is_absolute():
            resolved_target = (base_prefix + target_prefix).replace("//", "/")
        else:
            resolved_target = target_prefix

        alias_prefix = alias_prefix.replace("\\", "/")
        resolved_target = resolved_target.replace("\\", "/")

        if alias_prefix:
            aliases[alias_prefix] = resolved_target

    return aliases


# ---- Relative import resolver ----

def _normalize_posix_path(path_str: str) -> str:
    """
    Normalize a POSIX-style path, resolving . and .. segments without
    filesystem access.
    """
    parts = path_str.split("/")
    result: List[str] = []
    for part in parts:
        if part == "..":
            if result and result[-1] != "..":
                result.pop()
            else:
                result.append(part)
        elif part == "." or part == "":
            pass
        else:
            result.append(part)
    return "/".join(result)


def resolve_import(
    import_path: str,
    source_file_path: str,
    all_file_paths: Set[str],
    aliases: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """
    Resolve an import string to an absolute repo-relative file path.

    Handles:
    - Relative imports starting with "." (unchanged behaviour)
    - TypeScript path alias imports (e.g. "@/components/Foo") when ``aliases``
      is provided.
    - Python absolute imports (e.g. "mypackage.module" -> "mypackage/module.py")

    Returns None if the import is an external package or cannot be resolved.
    """
    # Build a set for O(1) lookup with normalised separators
    all_paths_norm: Set[str] = {fp.replace("\\", "/") for fp in all_file_paths}
    # Map normalised path -> original path in all_file_paths
    norm_to_orig: Dict[str, str] = {fp.replace("\\", "/"): fp for fp in all_file_paths}

    extensions = [".ts", ".tsx", ".js", ".jsx", ".py", ""]
    index_names = ["index.ts", "index.tsx", "index.js", "index.jsx", "__init__.py"]

    # Node16/bundler convention: a ".js" specifier may refer to a ".ts" or
    # ".tsx" source (TS emits .js). ".mjs"/".cjs" map to ".ts" analogously.
    _JS_SPECIFIER_RE = re.compile(r"\.(js|mjs|cjs)$")

    def _try_path(candidate_base_norm: str) -> Optional[str]:
        """Try candidate path with extensions and index fallbacks."""
        for ext in extensions:
            full = candidate_base_norm + ext
            if full in all_paths_norm:
                return norm_to_orig[full]
        for idx in index_names:
            full = candidate_base_norm.rstrip("/") + "/" + idx
            if full in all_paths_norm:
                return norm_to_orig[full]

        # TypeScript fallback: an explicit ".js"/".mjs"/".cjs" specifier with
        # no matching file of that name may refer to a ".ts"/".tsx"/".jsx"
        # source. The direct (explicit) file check above already ran and
        # took precedence, so this only fires when no .js file exists.
        m = _JS_SPECIFIER_RE.search(candidate_base_norm)
        if m:
            stripped = candidate_base_norm[: candidate_base_norm.rfind(".")]
            for ext in (".ts", ".tsx", ".jsx"):
                if stripped + ext in all_paths_norm:
                    return norm_to_orig[stripped + ext]
            for idx in ("index.ts", "index.tsx"):
                full = stripped.rstrip("/") + "/" + idx
                if full in all_paths_norm:
                    return norm_to_orig[full]
        return None

    # --- Relative import ---
    if import_path.startswith("."):
        source_dir = str(Path(source_file_path.replace("\\", "/")).parent).replace("\\", "/")
        
        # Detect format: TypeScript uses "./path" or "../path" (slash after dots)
        # Python uses ".module" or "..utils" or "...pkg.sub" (no slash after dots)
        is_ts_style = "/" in import_path
        
        if is_ts_style:
            # TypeScript-style: "./module" or "../utils/Validation"
            candidate_raw = source_dir + "/" + import_path
            candidate_norm = _normalize_posix_path(candidate_raw)
        else:
            # Python-style: ".module", "..utils", "...common.base"
            # Count leading dots
            dot_count = 0
            for char in import_path:
                if char == ".":
                    dot_count += 1
                else:
                    break
            
            # Extract the module path after dots (dots in module name -> slashes)
            module_part = import_path[dot_count:].replace(".", "/")
            
            # First dot = current directory; each additional dot = one level up
            parent_levels = max(0, dot_count - 1)
            parts = source_dir.split("/")
            for _ in range(parent_levels):
                if parts:
                    parts.pop()
            base_dir = "/".join(parts) if parts else ""
            
            if module_part:
                candidate_raw = base_dir + "/" + module_part if base_dir else module_part
            else:
                # bare dots only (e.g., "." means current package)
                candidate_raw = base_dir
            
            candidate_norm = _normalize_posix_path(candidate_raw)
        
        return _try_path(candidate_norm)

    # --- Alias import ---
    if aliases:
        for alias_prefix, target_prefix in aliases.items():
            if import_path.startswith(alias_prefix):
                remainder = import_path[len(alias_prefix):]
                candidate_raw = target_prefix.rstrip("/") + "/" + remainder
                candidate_norm = _normalize_posix_path(candidate_raw)
                result = _try_path(candidate_norm)
                if result is not None:
                    return result

    # --- Python absolute import ---
    # Try converting dotted path to file path (e.g., "mypackage.module" -> "mypackage/module.py")
    # Also try bare package names (e.g., "mypackage" -> "mypackage/__init__.py")
    if not import_path.startswith("/"):
        # Only try if it looks like a local module (letters/digits/dots/underscores)
        if import_path.replace(".", "").replace("_", "").isalnum():
            candidate_path = import_path.replace(".", "/")
            candidate_norm = _normalize_posix_path(candidate_path)
            result = _try_path(candidate_norm)
            if result is not None:
                return result

    # External package — not a local file
    return None


# ---- ZIP scanner ----

# External-attribute bits for Unix symlinks stored in ZIP archives
_UNIX_SYMLINK_ATTR = 0xA000_0000

# Reject Windows absolute paths and device paths: C:\, \\server\, etc.
_WINDOWS_ABS_RE = re.compile(r"""^(?:[A-Za-z]:[/\\]|\\\\|//)""")


class _EntryTooLargeError(Exception):
    """Raised when a ZIP entry exceeds the per-file decompressed byte limit."""


def _read_entry_bounded(zf: zipfile.ZipFile, entry: zipfile.ZipInfo, max_bytes: int) -> bytes:
    """
    Read a ZIP entry in chunks, counting actual decompressed bytes.

    Raises _EntryTooLargeError if the entry decompresses to more than max_bytes.
    This is the definitive defence against metadata-lying ZIP bombs at the
    per-entry level: we never decompress more than max_bytes for a single file,
    regardless of what entry.file_size says.

    Raises zipfile.BadZipFile or other IO exceptions on corrupt data.
    """
    _CHUNK = 64 * 1024  # 64 KB read chunks
    buf = io.BytesIO()
    total = 0
    with zf.open(entry) as fh:
        while True:
            chunk = fh.read(_CHUNK)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise _EntryTooLargeError(
                    f"Entry {entry.filename!r} decompresses to more than {max_bytes} bytes"
                )
            buf.write(chunk)
    return buf.getvalue()


def _is_path_safe(entry_path: str) -> bool:
    """
    Return True only when ``entry_path`` is a safe relative POSIX path.

    Rejects:
    - Absolute POSIX paths starting with "/"
    - Windows absolute paths ("C:\\", "\\\\server")
    - Any path component that is ".." (parent traversal)
    - Null bytes embedded in the path
    - Paths whose normalised form begins with ".."
    """
    if "\x00" in entry_path:
        return False
    if entry_path.startswith("/"):
        return False
    if _WINDOWS_ABS_RE.match(entry_path):
        return False
    # Normalise Windows separators for component checks
    normalised = entry_path.replace("\\", "/")
    components = normalised.split("/")
    if ".." in components:
        return False
    # Double-check resolved path stays inside root
    resolved = _normalize_posix_path(normalised)
    if resolved.startswith(".."):
        return False
    return True


def scan_zip_archive(zip_bytes: bytes) -> Dict[str, FileInfo]:
    """
    Scan a ZIP archive and return a mapping of file_id -> FileInfo.

    Security enforced:
    - Compressed archive size cap (MAX_ARCHIVE_SIZE)
    - Total uncompressed size cap (MAX_TOTAL_UNCOMPRESSED) — ZIP-bomb defence
    - Per-entry compression ratio cap (MAX_COMPRESSION_RATIO) — ratio defence
    - Per-entry uncompressed size cap (MAX_FILE_SIZE)
    - Total ZIP entry count cap (MAX_ZIP_ENTRIES)
    - Source file count cap (MAX_FILE_COUNT)
    - Path traversal (POSIX "..", absolute POSIX, Windows absolute)
    - Windows path separator normalisation
    - Symlink blocking (Unix external attributes)
    - Never executes uploaded code
    """
    if len(zip_bytes) > MAX_ARCHIVE_SIZE:
        raise ValueError(
            f"Archive exceeds the maximum compressed size of "
            f"{MAX_ARCHIVE_SIZE // (1024 * 1024)} MB"
        )

    file_infos: Dict[str, FileInfo] = {}
    raw_sources: Dict[str, str] = {}

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            all_entries = zf.infolist()

            # Guard against ZIP archives with absurdly large central directories
            if len(all_entries) > MAX_ZIP_ENTRIES:
                raise ValueError(
                    f"Archive contains {len(all_entries)} entries, "
                    f"exceeding the limit of {MAX_ZIP_ENTRIES}."
                )

            candidates: List[zipfile.ZipInfo] = []
            tsconfig_entries: List[zipfile.ZipInfo] = []
            total_uncompressed = 0

            for entry in all_entries:
                if entry.is_dir():
                    continue

                # --- Symlink check (Unix external attributes) ---
                # The upper 16 bits of external_attr carry Unix mode bits.
                unix_mode = (entry.external_attr >> 16) & 0xFFFF
                if unix_mode and (unix_mode & 0xF000) == 0xA000:
                    logger.warning(f"Skipping symlink entry: {entry.filename}")
                    continue

                # --- Path safety ---
                if not _is_path_safe(entry.filename):
                    logger.warning(f"Skipping unsafe path: {entry.filename!r}")
                    continue

                # Normalise Windows separators in the stored path
                entry_path = entry.filename.replace("\\", "/")

                # --- Per-entry compression ratio (ZIP-bomb defence) ---
                # NOTE: compress_size and file_size come from ZIP metadata and are
                # attacker-controlled.  We use them only as an early filter here;
                # the definitive decompressed-byte count happens during the actual
                # read below.
                compressed_size = entry.compress_size
                uncompressed_size = entry.file_size
                if (compressed_size > 0 and uncompressed_size > 0 and
                        uncompressed_size > compressed_size * MAX_COMPRESSION_RATIO):
                    logger.warning(
                        f"Skipping high-ratio entry ({uncompressed_size}/{compressed_size}): "
                        f"{entry_path}"
                    )
                    continue

                # --- Accumulate total uncompressed size from METADATA only as pre-filter ---
                # Actual byte counting happens during the read phase below.
                total_uncompressed += max(0, uncompressed_size)
                if total_uncompressed > MAX_TOTAL_UNCOMPRESSED:
                    raise ValueError(
                        f"Archive total uncompressed size exceeds "
                        f"{MAX_TOTAL_UNCOMPRESSED // (1024 * 1024)} MB"
                    )

                path = Path(entry_path)
                parts = path.parts

                # Skip excluded directories
                if any(part in EXCLUDED_DIRS for part in parts):
                    continue

                # Collect tsconfig.json separately
                if path.name == "tsconfig.json":
                    tsconfig_entries.append(entry)
                    continue

                suffix = path.suffix.lower()
                if suffix not in EXTENSION_TO_TYPE:
                    continue

                # Metadata-based size check: skip files reported as huge without reading them
                if uncompressed_size > MAX_FILE_SIZE:
                    logger.warning(f"Skipping oversized file (metadata): {entry_path}")
                    continue

                candidates.append(entry)

            if len(candidates) > MAX_FILE_COUNT:
                raise ValueError(
                    f"Archive has {len(candidates)} analysable source files, "
                    f"exceeding the limit of {MAX_FILE_COUNT}. "
                    "Zip the project without node_modules, .git or build output."
                )

            # Read tsconfig files for alias resolution — with actual-byte cap
            for entry in tsconfig_entries:
                entry_path = entry.filename.replace("\\", "/")
                try:
                    raw = _read_entry_bounded(zf, entry, MAX_FILE_SIZE)
                    raw_sources[entry_path] = raw.decode("utf-8", errors="replace")
                except _EntryTooLargeError:
                    logger.warning(f"Skipping oversized tsconfig: {entry_path}")
                except Exception as e:
                    logger.warning(f"Cannot read {entry_path}: {e}")

            # Track actual total decompressed bytes during real reads
            actual_total_bytes = 0
            for entry in candidates:
                entry_path = entry.filename.replace("\\", "/")
                try:
                    raw = _read_entry_bounded(zf, entry, MAX_FILE_SIZE)
                except _EntryTooLargeError:
                    logger.warning(f"Skipping file exceeding actual size limit: {entry_path}")
                    continue
                except Exception as e:
                    logger.warning(f"Cannot read {entry_path}: {e}")
                    continue

                actual_total_bytes += len(raw)
                if actual_total_bytes > MAX_TOTAL_UNCOMPRESSED:
                    raise ValueError(
                        f"Archive total decompressed content exceeds "
                        f"{MAX_TOTAL_UNCOMPRESSED // (1024 * 1024)} MB"
                    )

                source = raw.decode("utf-8", errors="replace")
                raw_sources[entry_path] = source

    except zipfile.BadZipFile as e:
        raise ValueError(f"Invalid ZIP archive: {e}")

    # Load TypeScript path aliases from tsconfig.json if present
    aliases = load_ts_path_aliases(raw_sources)

    # Build the set of actual source file paths (exclude tsconfig.json entries)
    all_paths = {
        p for p in raw_sources
        if Path(p).suffix.lower() in EXTENSION_TO_TYPE
    }

    for file_path, source in raw_sources.items():
        path = Path(file_path)
        suffix = path.suffix.lower()
        if suffix not in EXTENSION_TO_TYPE:
            continue

        name = path.name
        file_type = EXTENSION_TO_TYPE.get(suffix, FileType.unknown)

        if file_type == FileType.python:
            raw_imports = extract_py_imports(source)
            exports = extract_py_exports(source)
        else:
            raw_imports = extract_ts_imports(source)
            exports = extract_ts_exports(source)

        resolved_imports: List[str] = []
        for imp in raw_imports:
            if imp.startswith("."):
                resolved = resolve_import(imp, file_path, all_paths)
            elif file_type == FileType.python:
                resolved = resolve_import(imp, file_path, all_paths)
            elif aliases:
                resolved = resolve_import(imp, file_path, all_paths, aliases)
            else:
                resolved = None
            if resolved:
                resolved_imports.append(resolved)

        category = classify_category(name, file_path)
        is_test = category == ModuleCategory.test

        file_id = file_path.replace("\\", "/")
        lines = source.count("\n") + 1

        file_infos[file_id] = FileInfo(
            id=file_id,
            name=name,
            path=file_id,
            file_type=file_type,
            category=category,
            imports=resolved_imports,
            exports=exports,
            is_test=is_test,
            size_bytes=len(source.encode("utf-8")),
            line_count=lines,
        )

    return file_infos


def scan_directory(directory: str) -> Dict[str, FileInfo]:
    """
    Scan a local directory (used for demo repo loading only).
    Security: never executes scanned files.
    """
    file_infos: Dict[str, FileInfo] = {}
    raw_sources: Dict[str, str] = {}
    base = Path(directory).resolve()

    # Load TypeScript path aliases from the shallowest tsconfig.json if present
    aliases: Dict[str, str] = {}
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]
        if "tsconfig.json" in files:
            tsconfig_path = str(Path(root) / "tsconfig.json")
            aliases = load_ts_path_aliases_from_file(tsconfig_path)
            break  # use the first (shallowest) tsconfig.json

    for root, dirs, files in os.walk(base):
        # In-place filter excluded dirs
        dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]

        for fname in files:
            full_path = Path(root) / fname
            suffix = full_path.suffix.lower()
            if suffix not in EXTENSION_TO_TYPE:
                continue

            rel_path = str(full_path.relative_to(base)).replace("\\", "/")

            try:
                content = full_path.read_text(encoding="utf-8", errors="replace")
            except Exception as e:
                logger.warning(f"Cannot read {full_path}: {e}")
                continue

            if len(content) > MAX_FILE_SIZE:
                logger.warning(f"Skipping oversized file: {rel_path}")
                continue

            raw_sources[rel_path] = content

    all_paths = set(raw_sources.keys())

    for rel_path, source in raw_sources.items():
        path = Path(rel_path)
        name = path.name
        suffix = path.suffix.lower()
        file_type = EXTENSION_TO_TYPE.get(suffix, FileType.unknown)

        if file_type == FileType.python:
            raw_imports = extract_py_imports(source)
            exports = extract_py_exports(source)
        else:
            raw_imports = extract_ts_imports(source)
            exports = extract_ts_exports(source)

        resolved_imports: List[str] = []
        for imp in raw_imports:
            if imp.startswith("."):
                resolved = resolve_import(imp, rel_path, all_paths)
            elif file_type == FileType.python:
                # Absolute Python package imports are repo-relative paths.
                resolved = resolve_import(imp, rel_path, all_paths)
            elif aliases:
                resolved = resolve_import(imp, rel_path, all_paths, aliases)
            else:
                resolved = None
            if resolved:
                resolved_imports.append(resolved)

        category = classify_category(name, rel_path)
        is_test = category == ModuleCategory.test
        lines = source.count("\n") + 1

        file_infos[rel_path] = FileInfo(
            id=rel_path,
            name=name,
            path=rel_path,
            file_type=file_type,
            category=category,
            imports=resolved_imports,
            exports=exports,
            is_test=is_test,
            size_bytes=len(source.encode("utf-8")),
            line_count=lines,
        )

    return file_infos
