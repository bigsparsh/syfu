import os
import shutil
from pathlib import Path
from uuid import uuid4

from langchain_core.tools import tool
from platformdirs import user_cache_path
from pydantic import Field

from background.utils.cache import ensure_cache_structure

ensure_cache_structure()
cache_path = Path(os.environ.get("SYFU_HOME") or user_cache_path("syfu"))

BRAIN_DIR = cache_path / "brain"
INDEX_FILE = BRAIN_DIR / "index.md"


def _resolve_brain_path(file_path: str) -> Path:
    """Resolves a brain-relative path, jailing it inside BRAIN_DIR.

    Raises:
        ValueError: If the path escapes the brain directory or targets index.md.
    """
    if Path(file_path).anchor or ":" in file_path or ".." in Path(file_path).parts:
        raise ValueError("Expected a relative brain path")
    target = (BRAIN_DIR / file_path).resolve()
    target.relative_to(BRAIN_DIR.resolve())
    if target == BRAIN_DIR.resolve() / "index.md":
        raise ValueError(
            "index.md is managed automatically, use update_index to edit it"
        )
    return target


def _index_path():
    if INDEX_FILE.resolve() != BRAIN_DIR.resolve() / "index.md":
        raise ValueError("Unexpected index link")
    return INDEX_FILE


def _refresh_index_link(old_rel: str, new_rel: str) -> int:
    """Rewrites index.md links pointing at old_rel to new_rel. Returns lines updated."""
    if not INDEX_FILE.exists():
        return 0
    lines = _index_path().read_text(encoding="utf-8").splitlines(keepends=True)
    updated = [line.replace(f"({old_rel})", f"({new_rel})") for line in lines]
    count = sum(1 for before, after in zip(lines, updated) if before != after)
    if count:
        _index_path().write_text("".join(updated), encoding="utf-8")
    return count


def _remove_index_entry(rel: str) -> int:
    """Drops index.md lines linking to rel. Returns lines removed."""
    if not INDEX_FILE.exists():
        return 0
    lines = _index_path().read_text(encoding="utf-8").splitlines(keepends=True)
    kept = [line for line in lines if f"({rel})" not in line]
    if len(kept) != len(lines):
        _index_path().write_text("".join(kept), encoding="utf-8")
    return len(lines) - len(kept)


@tool()
def get_index() -> str:
    """
    Gets the brain index where each index is an markdown file name which is present in different folders inside the brain dir.
    """
    print("[tool-invoke][get-index]")
    with open(_index_path(), "r", encoding="utf-8") as f:
        return f.read()


@tool()
def update_index(data: str) -> str:
    """
    Updates the current index with the new files or folders that have been created or deleted.
    Note: This replaces the previous index and overwrites the date give, so be sure to include the previous data as well as the new one.
    """

    print("[tool-invoke][update-index]")
    with open(_index_path(), "w", encoding="utf-8") as f:
        f.write(data)


@tool()
def list_brain(folder: str = "") -> str:
    """
    Just performs a `ls` command in the brain directory to get all the folders and files inside it.
    Agrs:
        folder (str): This is the path of the folder inside the brain directory that needs to be checked
    Output:
        str: All all elements inside the brain folder
    """
    print("[tool-invoke][list-brain]")
    directory = _resolve_brain_path(folder)
    return "\n".join(sorted(item.name for item in directory.iterdir()))


@tool()
def update_brain_file(file_path: str, data: str):
    """
    Update any particular file inside the brain.
    Note: The file will be overwritten by using this function. So, keep the older content along with the newer content in order to update properly.
    Agrs:
        file_path (str): The path of file inside the brain folder that needs to be updated.
        data (str): The data that needs to be updated inside the file.
    """

    print("[tool-invoke][update-brain-file]")
    with open(_resolve_brain_path(file_path), "w", encoding="utf-8") as f:
        f.write(data)


@tool()
def get_brain_file(file_path: str):
    """
    Fetches the content of the brain file
    Agrs:
        file_path (str): The path of file inside the brain folder that needs to be read.
    """

    print("[tool-invoke][get-brain-file]")
    with open(_resolve_brain_path(file_path), "r", encoding="utf-8") as f:
        return f.read()


@tool()
def create_brain_folder(path: str):
    """
    Creates a new folder in brain folder.
    Agrs:
        path (str): Name of the new folder to be created.
    """
    print("[tool-invoke][create-brain-folder]")
    folder = _resolve_brain_path(path)
    folder.mkdir(parents=True, exist_ok=True)


@tool()
def create_brain_file(
    path: str = Field(
        description="Relative Markdown path, e.g. Projects/tasks.md."
    ),
    header: str = "---\n---",
):
    """
    Create a new markdown file in the brain folder or any top level folder inside the brain folder.
    NOTE: The base path is already in the brain folder. So, if a file needs to be present in the base brain folder then DO NOT add the folder name.
    Agrs:
        path (str): Path of the folder and the name of the file to create inside the brain folder.
        header (str): Header of the markdown file that describes the information that is to be stored in here.
    """

    print("[tool-invoke][create-brain-file]")
    with open(_resolve_brain_path(path), "x", encoding="utf-8") as f:
        f.write(header)


@tool()
def move_brain_file(source: str, destination: str) -> str:
    """
    Moves (or renames) a markdown file between category folders inside the brain folder.
    Use this to reorganize topics, e.g. moving a file from Research/ to Marine-Biology/.
    The destination folder must already exist, create it first with create_brain_folder.
    The brain index is updated automatically, do not call update_index for this.
    Agrs:
        source (str): Current brain-relative path of the file, e.g. 'Research/Whale-Shark.md'.
        destination (str): New brain-relative path of the file, e.g. 'Marine-Biology/Whale-Shark.md'.
    Output:
        str: Confirmation of the move and the index update.
    """

    print("[tool-invoke][move-brain-file]")
    try:
        src = _resolve_brain_path(source)
        dst = _resolve_brain_path(destination)
    except ValueError as err:
        return f"Error: {err}"
    if not src.is_file():
        return f"Error: source file '{source}' does not exist inside the brain folder"
    if dst.exists():
        return f"Error: destination '{destination}' already exists, delete or rename it first"
    if not dst.parent.is_dir():
        return f"Error: destination folder '{dst.parent.name}' does not exist, create it first with create_brain_folder"
    shutil.move(str(src), str(dst))
    old_rel = src.relative_to(BRAIN_DIR.resolve()).as_posix()
    new_rel = dst.relative_to(BRAIN_DIR.resolve()).as_posix()
    touched = _refresh_index_link(old_rel, new_rel)
    return f"Moved '{old_rel}' to '{new_rel}' and updated {touched} index link(s)"


@tool()
def delete_brain_file(file_path: str) -> str:
    """
    Deletes a markdown file inside the brain folder.
    The brain index is updated automatically, do not call update_index for this.
    Agrs:
        file_path (str): Brain-relative path of the file to delete, e.g. 'Tech/Old-Setup.md'.
    Output:
        str: Confirmation of the deletion and the index update.
    """

    print("[tool-invoke][delete-brain-file]")
    try:
        target = _resolve_brain_path(file_path)
    except ValueError as err:
        return f"Error: {err}"
    if not target.exists():
        return f"Error: file '{file_path}' does not exist inside the brain folder"
    if not target.is_file():
        return f"Error: '{file_path}' is a folder, only files can be deleted"
    target.unlink()
    rel = target.relative_to(BRAIN_DIR.resolve()).as_posix()
    removed = _remove_index_entry(rel)
    return f"Deleted '{rel}' and removed {removed} index link(s)"


@tool()
def get_uuid():
    """
    Returns a new and unique UUIDv4.
    Output:
        str : A unique UUID
    """
    return uuid4()
