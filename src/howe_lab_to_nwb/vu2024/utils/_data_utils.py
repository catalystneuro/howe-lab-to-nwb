import re
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Union

import numpy as np
from pymatreader import read_mat

import pandas as pd


def _get_subject_metadata_from_dataframe(subject_id: str, data_table: pd.DataFrame) -> dict:
    """
    Returns the subject metadata from the data table.

    Parameters
    ----------
    subject_id : str
        The identifier of the subject (e.g. 'DL18').
    data_table : pd.DataFrame
        The data table containing the subject metadata:
        Required columns: 'MouseID', 'Date of Birth'
        Optional columns: 'Sex', 'Genotype', 'Strain'
    """
    if "MouseID" not in data_table.columns:
        raise ValueError(f"The 'MouseID' column is missing from the data table.")
    mouse_id_without_dashes = data_table["MouseID"].map(lambda x: x.replace("-", ""))
    mouse_metadata = data_table.loc[mouse_id_without_dashes == str(subject_id)]
    if mouse_metadata.empty:
        raise ValueError(f"Metadata for '{subject_id}' not found.")

    mouse_metadata = mouse_metadata.to_dict(orient="records")[0]
    date_of_birth = datetime.strptime(mouse_metadata["Date of Birth"], "%Y-%m-%d")
    return dict(
        Subject=dict(
            subject_id=mouse_metadata["MouseID"],
            date_of_birth=date_of_birth,
            sex=mouse_metadata["Sex"] if "Sex" in mouse_metadata else "U",
            genotype=mouse_metadata["Genotype"] if "Genotype" in mouse_metadata else None,
            strain=mouse_metadata["Strain"] if "Strain" in mouse_metadata else None,
            species="Mus musculus",
        ),
    )


def _get_ttl_stream_name_from_file_path(file_path: str) -> str:
    """
    Returns the TTL stream name from the file path.

    Parameters
    ----------
    file_path : str
        The file path containing the TTL stream name (e.g. 'ttlIn1', 'ttlIn2').
    """
    pattern = re.compile(r"(ttlIn1|ttlIn2)")
    # Search for the pattern in the provided string
    match = pattern.search(str(file_path))
    ttl_stream_name = match.group(0) if match else None
    if ttl_stream_name is None:
        raise ValueError(f"TTL stream name (ttlIn1, ttlIn2) not found in '{file_path}'.")

    return ttl_stream_name


def _get_indicator_from_aav_string(aav_string: str) -> str:
    """
    Returns the indicator from the AAV string.

    Parameters
    ----------
    aav_string : str
        The AAV string containing the indicator (e.g. 'pAAV-CAG-dLight1.3b (AAV5)' -> 'dLight1.3b').
    """
    pattern = re.compile(r"(dLight1\.3b|GCaMP7f|Ach3\.0|jRGECO1a|tdTomato|rDA3m)")
    # Search for the pattern in the provided string
    match = pattern.search(aav_string)
    # If a match is found, return the matched string; otherwise, return None
    indicator = match.group(0) if match else None
    if indicator is None:
        raise ValueError(
            f"Indicator (dLight1.3b, GCaMP7f, Ach3.0, jRGECO1a, tdTomato, rDA3m) not found in {aav_string}."
        )

    return indicator


def _get_stimulated_fiber_numbers(
    session_folder_path: Union[str, Path], raw_behavior_file_name: str
) -> Optional[List[int]]:
    """
    Returns the numbers of the fibers that delivered the optogenetic stimulation in a session (starting at 1).

    The numbers are read from the 'stimFibers.mat' file of the session folder. For the sessions without this file,
    the number is in the name of the raw behavior file (e.g. 'opto2_stim_stria_13_2023.03.14_13.40.05.mat' -> 13,
    'opto10-fib13_2023.10.05_18.35.02.mat' -> 13). Returns None when neither tells the stimulated fibers.

    Parameters
    ----------
    session_folder_path : str or Path
        The folder of the session.
    raw_behavior_file_name : str
        The name of the raw behavior file of the session.
    """
    stimulated_fibers_file_path = Path(session_folder_path) / "stimFibers.mat"
    if stimulated_fibers_file_path.exists():
        stimulated_fibers = read_mat(filename=str(stimulated_fibers_file_path))["stimFibers"]
        return [int(fiber_number) for fiber_number in np.atleast_1d(stimulated_fibers)]

    match = re.search(r"(?:fiber|fib|stim_stria_|stim_)(\d+)_", raw_behavior_file_name)
    if match is None:
        return None
    return [int(match.group(1))]


def _get_raw_behavior_file_name(file_name: str) -> str:
    """
    Returns the name of the raw behavior file with the '.mat' extension.

    The data table gives some of the raw behavior files without the extension
    (e.g. '842-threeCue_2022.11.18_16.09.28' -> '842-threeCue_2022.11.18_16.09.28.mat').
    """
    file_name = str(file_name)
    if file_name.endswith(".mat"):
        return file_name
    return f"{file_name}.mat"


def _get_raw_imaging_file_path(session_folder_path: Union[str, Path], file_name: str) -> Path:
    """
    Returns the path of the raw imaging file of a session.

    When the file named in the data table is not in the session folder, the single .cxd file that starts with the
    same name is returned (e.g. '842-3directionPav00051.cxd' -> '842-3directionPav00051-001.cxd').

    Parameters
    ----------
    session_folder_path : str or Path
        The folder of the session.
    file_name : str
        The name of the raw imaging file in the data table.
    """
    session_folder_path = Path(session_folder_path)
    file_path = session_folder_path / file_name
    if file_path.exists():
        return file_path

    file_paths = list(session_folder_path.glob(f"{file_path.stem}*.cxd"))
    if len(file_paths) != 1:
        raise FileNotFoundError(
            f"The raw imaging file '{file_name}' is not in '{session_folder_path}', and {len(file_paths)} .cxd files "
            "start with the same name."
        )
    return file_paths[0]
