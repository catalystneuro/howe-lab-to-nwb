"""Tests of the time of the first frame of a movie on the clock of the behavior recording."""

import numpy as np
import pytest

from howe_lab_to_nwb.vu2024.utils import get_first_frame_time

FRAME_PERIOD = 1 / 30.0


def test_behavior_file_that_starts_at_the_first_frame():
    frame_pulse_times = 5.0 + np.arange(100) * FRAME_PERIOD
    behavior_starting_time = frame_pulse_times[0] + FRAME_PERIOD / 2

    first_frame_time = get_first_frame_time(
        frame_pulse_times=frame_pulse_times, behavior_starting_time=behavior_starting_time, num_frames_in_file=100
    )

    assert first_frame_time == pytest.approx(behavior_starting_time)


def test_behavior_file_that_starts_at_a_later_frame():
    frame_pulse_times = 5.0 + np.arange(100) * FRAME_PERIOD
    behavior_starting_time = frame_pulse_times[20] + FRAME_PERIOD / 2

    first_frame_time = get_first_frame_time(
        frame_pulse_times=frame_pulse_times, behavior_starting_time=behavior_starting_time, num_frames_in_file=100
    )

    assert first_frame_time == pytest.approx(frame_pulse_times[0] + FRAME_PERIOD / 2)


def test_behavior_times_equal_to_the_pulse_times_have_no_offset():
    frame_pulse_times = 5.0 + np.arange(100) * FRAME_PERIOD

    first_frame_time = get_first_frame_time(
        frame_pulse_times=frame_pulse_times,
        behavior_starting_time=frame_pulse_times[1],
        num_frames_in_file=100,
        first_frame_index=1,
    )

    assert first_frame_time == pytest.approx(frame_pulse_times[1])


def test_movie_is_the_pulse_train_with_the_number_of_frames_of_the_file():
    first_movie_pulse_times = 5.0 + np.arange(40) * FRAME_PERIOD
    second_movie_pulse_times = 60.0 + np.arange(100) * FRAME_PERIOD
    frame_pulse_times = np.concatenate((first_movie_pulse_times, second_movie_pulse_times))

    # The processed behavior file belongs to the first movie and the imaging file to the second one.
    first_frame_time = get_first_frame_time(
        frame_pulse_times=frame_pulse_times,
        behavior_starting_time=first_movie_pulse_times[0] + FRAME_PERIOD / 2,
        num_frames_in_file=100,
    )

    assert first_frame_time == pytest.approx(second_movie_pulse_times[0] + FRAME_PERIOD / 2)


def test_behavior_recording_that_stops_before_the_camera():
    frame_pulse_times = 5.0 + np.arange(86) * FRAME_PERIOD

    first_frame_time = get_first_frame_time(
        frame_pulse_times=frame_pulse_times, behavior_starting_time=frame_pulse_times[0], num_frames_in_file=100
    )

    assert first_frame_time == pytest.approx(frame_pulse_times[0])


def test_no_pulse_train_with_the_number_of_frames_of_the_file():
    frame_pulse_times = 5.0 + np.arange(100) * FRAME_PERIOD

    with pytest.raises(ValueError, match="trains of frame pulses"):
        get_first_frame_time(
            frame_pulse_times=frame_pulse_times, behavior_starting_time=frame_pulse_times[0], num_frames_in_file=1000
        )


def test_behavior_file_that_starts_before_the_first_pulse():
    frame_pulse_times = 5.0 + np.arange(100) * FRAME_PERIOD

    with pytest.raises(ValueError, match="before the first frame pulse"):
        get_first_frame_time(frame_pulse_times=frame_pulse_times, behavior_starting_time=1.0, num_frames_in_file=100)
