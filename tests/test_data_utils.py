"""Tests of the file names that the batch conversion reads from the data table."""

import pytest

from howe_lab_to_nwb.vu2024.utils._data_utils import _get_raw_behavior_file_name, _get_raw_imaging_file_path


@pytest.mark.parametrize(
    "file_name, expected",
    [
        ("842-threeCue_2022.11.18_16.09.28", "842-threeCue_2022.11.18_16.09.28.mat"),
        ("842-3directionPav_2022.11.23_17.41.56.mat", "842-3directionPav_2022.11.23_17.41.56.mat"),
    ],
)
def test_raw_behavior_file_name_has_the_mat_extension(file_name, expected):
    assert _get_raw_behavior_file_name(file_name) == expected


def test_raw_imaging_file_named_in_the_data_table_is_used(tmp_path):
    (tmp_path / "842-threeCue00038.cxd").touch()
    (tmp_path / "842-threeCue00038-001.cxd").touch()

    file_path = _get_raw_imaging_file_path(session_folder_path=tmp_path, file_name="842-threeCue00038.cxd")

    assert file_path == tmp_path / "842-threeCue00038.cxd"


def test_single_raw_imaging_file_that_starts_with_the_name_is_used(tmp_path):
    (tmp_path / "842-3directionPav00051-001.cxd").touch()
    (tmp_path / "842-3directionPav_2022.11.23_17.41.56.mat").touch()

    file_path = _get_raw_imaging_file_path(session_folder_path=tmp_path, file_name="842-3directionPav00051.cxd")

    assert file_path == tmp_path / "842-3directionPav00051-001.cxd"


def test_missing_or_ambiguous_raw_imaging_file_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="0 .cxd files"):
        _get_raw_imaging_file_path(session_folder_path=tmp_path, file_name="842-3directionPav00051.cxd")

    (tmp_path / "842-3directionPav00051-001.cxd").touch()
    (tmp_path / "842-3directionPav00051-002.cxd").touch()
    with pytest.raises(FileNotFoundError, match="2 .cxd files"):
        _get_raw_imaging_file_path(session_folder_path=tmp_path, file_name="842-3directionPav00051.cxd")
