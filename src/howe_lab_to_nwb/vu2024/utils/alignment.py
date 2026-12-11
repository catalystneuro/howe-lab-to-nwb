import numpy as np


def get_first_frame_time(
    frame_pulse_times: np.ndarray,
    behavior_starting_time: float,
    num_frames_in_file: int,
    first_frame_index: int = 0,
    max_num_missing_pulses: int = 50,
) -> float:
    """
    Return the time of a frame of a movie on the clock of the behavior recording.

    The camera sends one pulse for each frame to the behavior recording. The recording can hold the pulses of more
    than one movie, the processed behavior file can start after the first frame of the movie (when it was trimmed to
    the frames that two cameras have in common), and it can belong to a different movie than the imaging file.
    The time of the first sample of the processed behavior file is therefore not always the time of the first frame.

    The movie is the train of pulses with the number of pulses closest to the number of frames in the imaging file.
    The processed behavior file gives each frame the time of its pulse plus a fixed offset (zero or half a frame),
    which is kept so that the imaging and the behavior data use the same convention.

    Parameters
    ----------
    frame_pulse_times : np.ndarray
        The times of the rising edges of the frame pulses in the behavior recording, in seconds.
    behavior_starting_time : float
        The time of the first sample of the processed behavior file, in seconds.
    num_frames_in_file : int
        The number of frames in the imaging file.
    first_frame_index : int, default: 0
        The index in the imaging file of the frame to return the time of.
    max_num_missing_pulses : int, default: 50
        The largest accepted difference between the number of frames and the number of pulses of the movie.
        The behavior recording can stop shortly before the camera, in which case the last pulses are missing.
    """
    frame_pulse_times = np.asarray(frame_pulse_times, dtype="float64")
    if len(frame_pulse_times) < 2:
        raise ValueError("The behavior recording holds less than two frame pulses.")

    frame_period = np.median(np.diff(frame_pulse_times))
    train_starts = np.concatenate(([0], np.flatnonzero(np.diff(frame_pulse_times) > 3 * frame_period) + 1))
    train_lengths = np.diff(np.concatenate((train_starts, [len(frame_pulse_times)])))
    train_index = int(np.argmin(np.abs(train_lengths - num_frames_in_file)))
    if abs(int(train_lengths[train_index]) - num_frames_in_file) > max_num_missing_pulses:
        raise ValueError(
            f"The imaging file has {num_frames_in_file} frames, but the trains of frame pulses in the behavior "
            f"recording have {train_lengths.tolist()} pulses."
        )

    # Half a sample of the behavior recording (2 kHz) is added so that a time equal to a pulse time finds that pulse.
    behavior_pulse_index = int(np.searchsorted(frame_pulse_times, behavior_starting_time + 0.25e-3, side="right")) - 1
    if behavior_pulse_index < 0:
        raise ValueError(
            f"The processed behavior file starts at {behavior_starting_time} s, before the first frame pulse "
            f"at {frame_pulse_times[0]} s."
        )
    behavior_time_offset = max(behavior_starting_time - frame_pulse_times[behavior_pulse_index], 0.0)
    if behavior_time_offset >= frame_period:
        raise ValueError(
            f"The processed behavior file starts at {behavior_starting_time} s, which is not within a frame."
        )

    pulse_index = int(train_starts[train_index]) + first_frame_index
    if pulse_index >= len(frame_pulse_times):
        raise ValueError(f"The behavior recording has no pulse for the frame with index {first_frame_index}.")

    return float(frame_pulse_times[pulse_index] + behavior_time_offset)
