"""Tests of the temporal alignment of the Vu2024NWBConverter."""

from datetime import datetime, timezone

import numpy as np
import pytest
from numpy.testing import assert_allclose
from pynwb import NWBFile

from howe_lab_to_nwb.vu2024 import Vu2024NWBConverter
from howe_lab_to_nwb.vu2024.interfaces import CxdImagingInterface

# Frame times of a movie where two excitation wavelengths alternate at 36 frames per second with some jitter.
NUM_FRAMES = 12
FRAME_TIMES = np.arange(NUM_FRAMES) / 36.0 + np.linspace(0.0, 0.004, NUM_FRAMES) ** 2
TIME_INCREMENT = 1 / 36.0
# The pulses that the camera sends for each frame, on the clock of the behavior recording.
FRAME_PULSE_TIMES = 100.0 + np.arange(NUM_FRAMES) / 36.0
# The processed behavior files give each frame the time of its pulse plus half a frame.
BEHAVIOR_TIME_OFFSET = 0.5 / 36.0


class TimestampsInterface:
    """Stands in for the behavior and fiber photometry interfaces, which only hold timestamps in the alignment."""

    def __init__(self, timestamps=None, original_timestamps=None):
        self._timestamps = timestamps
        self._original_timestamps = original_timestamps

    def get_original_timestamps(self) -> np.ndarray:
        return self._original_timestamps

    def get_timestamps(self) -> np.ndarray:
        return self._timestamps

    def set_aligned_timestamps(self, aligned_timestamps: np.ndarray) -> None:
        self._timestamps = np.array(aligned_timestamps)


def make_converter(
    imaging_interface: CxdImagingInterface,
    behavior_timestamps: np.ndarray = None,
    frame_pulse_times: np.ndarray = FRAME_PULSE_TIMES,
):
    converter = Vu2024NWBConverter.__new__(Vu2024NWBConverter)
    converter.data_interface_objects = dict(
        Imaging=imaging_interface, FiberPhotometry=TimestampsInterface(original_timestamps=frame_pulse_times)
    )
    if behavior_timestamps is not None:
        converter.data_interface_objects.update(Behavior=TimestampsInterface(timestamps=behavior_timestamps))
    return converter


@pytest.mark.parametrize("frame_indices", [None, [0, 2, 4, 6, 8, 10], [1, 3, 5, 7, 9, 11]])
def test_imaging_and_fiber_photometry_use_the_frame_times_of_the_file(make_cxd_file, frame_indices):
    file_path = make_cxd_file(delta_ts=list(FRAME_TIMES), time_increment=TIME_INCREMENT)
    sampling_frequency = None if frame_indices is None else 18.0
    imaging_interface = CxdImagingInterface(
        file_path=file_path, frame_indices=frame_indices, sampling_frequency=sampling_frequency
    )
    selected_frames = slice(None) if frame_indices is None else frame_indices
    behavior_timestamps = FRAME_PULSE_TIMES[selected_frames] + BEHAVIOR_TIME_OFFSET
    converter = make_converter(imaging_interface=imaging_interface, behavior_timestamps=behavior_timestamps)

    converter.temporally_align_data_interfaces()

    frame_times = FRAME_TIMES[selected_frames]
    expected_timestamps = frame_times - frame_times[0] + behavior_timestamps[0]
    assert_allclose(imaging_interface.get_timestamps(), expected_timestamps, rtol=0, atol=1e-12)
    fiber_photometry_timestamps = converter.data_interface_objects["FiberPhotometry"].get_timestamps()
    assert_allclose(fiber_photometry_timestamps, expected_timestamps, rtol=0, atol=1e-12)


def test_behavior_starting_time_argument_is_used_without_behavior_interface(make_cxd_file):
    """The second wavelength of a dual-wavelength session has no behavior interface and gets its starting time."""
    file_path = make_cxd_file(delta_ts=list(FRAME_TIMES), time_increment=TIME_INCREMENT)
    frame_indices = [1, 3, 5, 7, 9, 11]
    imaging_interface = CxdImagingInterface(file_path=file_path, frame_indices=frame_indices, sampling_frequency=18.0)
    converter = make_converter(imaging_interface=imaging_interface)
    behavior_starting_time = FRAME_PULSE_TIMES[1] + BEHAVIOR_TIME_OFFSET

    converter.temporally_align_data_interfaces(behavior_starting_time=behavior_starting_time)

    expected_timestamps = FRAME_TIMES[frame_indices] - FRAME_TIMES[frame_indices[0]] + behavior_starting_time
    assert_allclose(imaging_interface.get_timestamps(), expected_timestamps, rtol=0, atol=1e-12)
    fiber_photometry_timestamps = converter.data_interface_objects["FiberPhotometry"].get_timestamps()
    assert_allclose(fiber_photometry_timestamps, expected_timestamps, rtol=0, atol=1e-12)


def test_behavior_file_that_starts_after_the_first_frame_does_not_shift_the_movie(make_cxd_file):
    """
    The processed behavior file of a camera that started before the other one is trimmed to the common frames.

    Its first sample is then the time of a later frame of the movie, and not the time of the first frame.
    """
    file_path = make_cxd_file(delta_ts=list(FRAME_TIMES), time_increment=TIME_INCREMENT)
    imaging_interface = CxdImagingInterface(file_path=file_path)
    num_trimmed_frames = 5
    behavior_timestamps = FRAME_PULSE_TIMES[num_trimmed_frames:] + BEHAVIOR_TIME_OFFSET
    converter = make_converter(imaging_interface=imaging_interface, behavior_timestamps=behavior_timestamps)

    converter.temporally_align_data_interfaces()

    expected_timestamps = FRAME_TIMES - FRAME_TIMES[0] + FRAME_PULSE_TIMES[0] + BEHAVIOR_TIME_OFFSET
    assert_allclose(imaging_interface.get_timestamps(), expected_timestamps, rtol=0, atol=1e-9)
    assert imaging_interface.get_timestamps()[0] < behavior_timestamps[0]


def test_movie_is_placed_at_its_own_train_of_frame_pulses(make_cxd_file):
    """The behavior recording can hold the pulses of an earlier movie, which the processed behavior file can cover."""
    file_path = make_cxd_file(delta_ts=list(FRAME_TIMES), time_increment=TIME_INCREMENT)
    imaging_interface = CxdImagingInterface(file_path=file_path)
    earlier_movie_pulse_times = 20.0 + np.arange(4) / 36.0
    frame_pulse_times = np.concatenate((earlier_movie_pulse_times, FRAME_PULSE_TIMES))
    behavior_timestamps = earlier_movie_pulse_times + BEHAVIOR_TIME_OFFSET
    converter = make_converter(
        imaging_interface=imaging_interface,
        behavior_timestamps=behavior_timestamps,
        frame_pulse_times=frame_pulse_times,
    )

    converter.temporally_align_data_interfaces()

    expected_timestamps = FRAME_TIMES - FRAME_TIMES[0] + FRAME_PULSE_TIMES[0] + BEHAVIOR_TIME_OFFSET
    assert_allclose(imaging_interface.get_timestamps(), expected_timestamps, rtol=0, atol=1e-9)


def test_without_frame_times_the_sampling_frequency_of_the_wavelength_is_used(make_cxd_file):
    file_path = make_cxd_file(delta_ts=[None] * NUM_FRAMES, time_increment=TIME_INCREMENT)
    frame_indices = [0, 2, 4, 6, 8, 10]
    with pytest.warns(UserWarning, match="frame times in the file are not used"):
        imaging_interface = CxdImagingInterface(
            file_path=file_path, frame_indices=frame_indices, sampling_frequency=18.0
        )
    converter = make_converter(imaging_interface=imaging_interface)

    converter.temporally_align_data_interfaces(behavior_starting_time=FRAME_PULSE_TIMES[0])

    expected_timestamps = FRAME_PULSE_TIMES[0] + np.arange(len(frame_indices)) / 18.0
    assert_allclose(imaging_interface.get_timestamps(), expected_timestamps, rtol=0, atol=1e-12)
    fiber_photometry_timestamps = converter.data_interface_objects["FiberPhotometry"].get_timestamps()
    assert_allclose(fiber_photometry_timestamps, expected_timestamps, rtol=0, atol=1e-12)


def test_one_photon_series_is_written_with_the_frame_times(make_cxd_file):
    from datetime import datetime, timezone

    from pynwb import NWBFile

    file_path = make_cxd_file(delta_ts=list(FRAME_TIMES), time_increment=TIME_INCREMENT)
    frame_indices = [1, 3, 5, 7, 9, 11]
    imaging_interface = CxdImagingInterface(file_path=file_path, frame_indices=frame_indices, sampling_frequency=18.0)
    converter = make_converter(imaging_interface=imaging_interface)
    converter.temporally_align_data_interfaces(behavior_starting_time=FRAME_PULSE_TIMES[1])

    nwbfile = NWBFile(
        session_description="test",
        identifier="test",
        session_start_time=datetime(2024, 1, 1, tzinfo=timezone.utc),
    )
    imaging_interface.add_to_nwbfile(
        nwbfile=nwbfile, metadata=imaging_interface.get_metadata(), photon_series_type="OnePhotonSeries"
    )

    one_photon_series = nwbfile.acquisition["OnePhotonSeries"]
    expected_timestamps = FRAME_TIMES[frame_indices] - FRAME_TIMES[frame_indices[0]] + FRAME_PULSE_TIMES[1]
    assert one_photon_series.rate is None
    assert_allclose(one_photon_series.timestamps, expected_timestamps, rtol=0, atol=1e-12)


class VideoStandIn:
    """Stands in for a video interface, which only receives timestamps in the alignment."""

    def __init__(self, file_path: str):
        self.source_data = dict(file_paths=[file_path])
        self.aligned_timestamps = None

    def set_aligned_timestamps(self, aligned_timestamps) -> None:
        self.aligned_timestamps = aligned_timestamps


def test_video_without_frame_pulses_is_left_unsynchronized(make_cxd_file, tmp_path):
    """A camera line without pulses gives no frame times, so the video keeps the timing of its file."""
    from scipy.io import savemat

    num_samples = 400
    pulses = np.zeros(num_samples)
    pulses[50:350:10] = 5.0
    ttl_file_path = tmp_path / "behavior.mat"
    savemat(ttl_file_path, dict(ttlIn3=pulses, ttlIn4=np.zeros(num_samples), timestamp=np.arange(num_samples) / 100.0))

    imaging_interface = CxdImagingInterface(
        file_path=make_cxd_file(delta_ts=list(FRAME_TIMES), time_increment=TIME_INCREMENT)
    )
    converter = make_converter(
        imaging_interface=imaging_interface, behavior_timestamps=FRAME_PULSE_TIMES + BEHAVIOR_TIME_OFFSET
    )
    converter.data_interface_objects["FiberPhotometry"].source_data = dict(ttl_file_path=str(ttl_file_path))
    video_with_pulses = VideoStandIn(file_path="mouse_video1.avi")
    video_without_pulses = VideoStandIn(file_path="mouse_video2.avi")
    converter.data_interface_objects.update(Video1=video_with_pulses, Video2=video_without_pulses)

    converter.temporally_align_data_interfaces()

    assert len(video_with_pulses.aligned_timestamps[0]) > 0
    assert video_without_pulses.aligned_timestamps is None
    assert converter.unsynchronized_video_keys == ["Video2"]

    nwbfile = NWBFile(
        session_description="test", identifier="test", session_start_time=datetime(2024, 1, 1, tzinfo=timezone.utc)
    )
    converter.add_unsynchronized_video(nwbfile=nwbfile, file_path="mouse_video2.avi", name="Video: mouse_video2")
    video = nwbfile.acquisition["Video: mouse_video2"]
    assert np.isnan(video.starting_time)
    assert video.rate == 30.0
    assert video.timestamps is None
    assert "cannot be aligned" in video.description
