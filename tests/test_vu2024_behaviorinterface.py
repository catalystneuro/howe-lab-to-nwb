"""Tests of the behavior data that the Vu2024BehaviorInterface writes."""

from datetime import datetime, timezone

import numpy as np
import pytest
from numpy.testing import assert_allclose, assert_array_equal
from pynwb import NWBFile
from scipy.io import savemat

from howe_lab_to_nwb.vu2024.interfaces import Vu2024BehaviorInterface
from howe_lab_to_nwb.vu2024.utils._data_utils import _get_stimulated_fiber_numbers

NUM_SAMPLES = 20
TIMESTAMPS = 2.0 + np.arange(NUM_SAMPLES) / 30.0


def make_binary_signal(on_samples: list) -> np.ndarray:
    signal = np.zeros(NUM_SAMPLES, dtype="uint8")
    signal[on_samples] = 1
    return signal


def write_behavior_file(tmp_path, **variables) -> str:
    file_path = tmp_path / "behavior_ttlIn1_movie1.mat"
    behavior_data = dict(
        timestamp=TIMESTAMPS,
        ballYaw=np.linspace(0.0, 1.0, NUM_SAMPLES),
        ballRoll=np.linspace(1.0, 2.0, NUM_SAMPLES),
        ballPitch=np.linspace(2.0, 3.0, NUM_SAMPLES),
    )
    behavior_data.update(variables)
    savemat(str(file_path), behavior_data)
    return str(file_path)


def convert(file_path: str) -> NWBFile:
    interface = Vu2024BehaviorInterface(file_path=file_path)
    nwbfile = NWBFile(
        session_description="test", identifier="test", session_start_time=datetime(2024, 1, 1, tzinfo=timezone.utc)
    )
    interface.add_to_nwbfile(nwbfile=nwbfile, metadata=interface.get_metadata())
    return nwbfile


def test_samples_without_a_time_are_not_written(tmp_path):
    """The behavior recording can stop before the camera, and the last sample then has no time."""
    timestamps = TIMESTAMPS.copy()
    timestamps[-1] = np.nan
    file_path = write_behavior_file(tmp_path, timestamp=timestamps, lick=make_binary_signal([3, 4, 18, 19]))

    nwbfile = convert(file_path)

    behavior = nwbfile.processing["behavior"]
    assert_allclose(behavior["AngularVelocity"].timestamps, TIMESTAMPS[:-1])
    assert behavior["AngularVelocity"].data.shape == (NUM_SAMPLES - 1,)
    assert behavior["Velocity"].data.shape == (NUM_SAMPLES - 1, 2)
    events = behavior["TimeIntervals"].to_dataframe()
    assert not events[["start_time", "stop_time"]].isna().any().any()
    assert_allclose(events["start_time"], [TIMESTAMPS[3]])
    assert_allclose(events["stop_time"], [TIMESTAMPS[5]])


def test_optogenetic_stimulation_and_both_sound_channels_are_written_as_events(tmp_path):
    file_path = write_behavior_file(
        tmp_path,
        squareSwitch=make_binary_signal([2, 3, 4, 10, 11]),
        stimulus_sound1=make_binary_signal([6]),
        stimulus_sound2=make_binary_signal([14, 15]),
    )

    nwbfile = convert(file_path)

    events = nwbfile.processing["behavior"]["TimeIntervals"].to_dataframe()
    stimulation = events[events["event_type"] == "OptogeneticStimulation"]
    assert_allclose(stimulation["start_time"], TIMESTAMPS[[2, 10]])
    assert_allclose(stimulation["stop_time"], TIMESTAMPS[[5, 12]])
    assert_allclose(events[events["event_type"] == "Tone1"]["start_time"], [TIMESTAMPS[6]])
    assert_allclose(events[events["event_type"] == "Tone2"]["start_time"], [TIMESTAMPS[14]])


def test_event_that_is_on_until_the_end_of_the_file_is_not_written(tmp_path):
    file_path = write_behavior_file(tmp_path, squareSwitch=make_binary_signal([17, 18, 19]))

    nwbfile = convert(file_path)

    assert "TimeIntervals" not in nwbfile.processing["behavior"].data_interfaces


def test_virmen_variables_are_written(tmp_path):
    virmen_phase = np.repeat([1.0, 2.0, 3.0, 1.0], 5)
    virmen_trial = np.repeat([1.0, 2.0], 10)
    file_path = write_behavior_file(tmp_path, virmen_phase=virmen_phase, virmen_trial=virmen_trial)

    nwbfile = convert(file_path)

    behavior = nwbfile.processing["behavior"]
    assert_array_equal(behavior["VirmenPhase"].data, virmen_phase)
    assert_array_equal(behavior["VirmenTrial"].data, virmen_trial)
    assert_allclose(behavior["VirmenPhase"].timestamps, TIMESTAMPS)
    assert "VirmenWorld" not in behavior.data_interfaces


def test_sessions_without_virmen_have_no_virmen_series(tmp_path):
    nwbfile = convert(write_behavior_file(tmp_path))

    assert set(nwbfile.processing["behavior"].data_interfaces) == {"AngularVelocity", "Velocity"}


def test_stimulated_fibers_are_read_from_the_stim_fibers_file(tmp_path):
    savemat(str(tmp_path / "stimFibers.mat"), dict(stimFibers=np.array([30, 11, 16])))

    stimulated_fiber_numbers = _get_stimulated_fiber_numbers(
        session_folder_path=tmp_path, raw_behavior_file_name="opto6-D1_combo1_2023.05.12_14.42.14.mat"
    )

    assert stimulated_fiber_numbers == [30, 11, 16]


@pytest.mark.parametrize(
    "raw_behavior_file_name, expected",
    [
        ("opto2_stim_stria_13_2023.03.14_13.40.05.mat", [13]),
        ("UG21_stim_12_2023.03.21_13.21.17.mat", [12]),
        ("opto10-fib13_2023.10.05_18.35.02.mat", [13]),
        ("opto2_stim_stria_2023.03.16_15.20.11.mat", None),
    ],
)
def test_stimulated_fiber_is_read_from_the_file_name_without_stim_fibers_file(
    tmp_path, raw_behavior_file_name, expected
):
    stimulated_fiber_numbers = _get_stimulated_fiber_numbers(
        session_folder_path=tmp_path, raw_behavior_file_name=raw_behavior_file_name
    )

    assert stimulated_fiber_numbers == expected
