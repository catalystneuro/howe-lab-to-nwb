from pathlib import Path
from typing import Optional, Union

import numpy as np
import pandas as pd
from neuroconv import BaseTemporalAlignmentInterface
from neuroconv.tools import get_module
from neuroconv.utils import get_base_schema, get_schema_from_hdmf_class
from pymatreader import read_mat
from pynwb import NWBFile, TimeSeries
from pynwb.epoch import TimeIntervals


class Vu2024BehaviorInterface(BaseTemporalAlignmentInterface):
    """
    Interface for reading the processed behavior data from .mat files from the Howe Lab.
    """

    display_name = "Vu2024Behavior"
    associated_suffixes = (".mat",)
    info = "Interface for behavior data (.mat) from the Howe Lab."

    def __init__(
        self,
        file_path: Union[str, Path],
        verbose: bool = True,
    ):
        """
        DataInterface for reading the processed behavior data from .mat files from the Howe Lab.

        Parameters
        ----------
        file_path : str or Path
            Path to the .mat file that contains the "binned" behavior data.
            ("*ttlIn1_movie1.mat" files)
        verbose : bool, default: True
            controls verbosity.
        """

        super().__init__(file_path=file_path, verbose=verbose)
        self._timestamps = None

    def get_original_timestamps(self) -> np.ndarray:
        filename = self.source_data["file_path"]
        behavior_data = read_mat(filename=filename)
        if "timestamp" not in behavior_data:
            raise ValueError(f"Expected 'timestamp' is not in '{filename}'.")
        timestamps = behavior_data["timestamp"]

        return timestamps

    def get_timestamps(self, stub_test: bool = False) -> np.ndarray:
        timestamps = self._timestamps if self._timestamps is not None else self.get_original_timestamps()
        if stub_test:
            return timestamps[:6000]
        return timestamps

    def _get_behavior_data_with_timestamps(self) -> tuple:
        """
        Return the behavior data and the timestamps without the samples that have no time.

        The behavior recording can stop before the camera, and the last sample of the file then has no time (NaN).
        """
        behavior_data = read_mat(filename=self.source_data["file_path"])
        timestamps = np.asarray(self.get_timestamps(), dtype="float64")
        has_time = ~np.isnan(timestamps)
        if has_time.all():
            return behavior_data, timestamps

        num_samples = len(timestamps)
        for name, values in behavior_data.items():
            if isinstance(values, np.ndarray) and values.ndim == 1 and len(values) == num_samples:
                behavior_data[name] = values[has_time]
        return behavior_data, timestamps[has_time]

    def set_aligned_timestamps(self, aligned_timestamps: np.ndarray) -> None:
        self._timestamps = np.array(aligned_timestamps)

    def get_metadata_schema(self) -> dict:
        metadata_schema = super().get_metadata_schema()
        metadata_schema["properties"]["Behavior"] = get_base_schema(tag="Behavior")
        time_series_schema = get_schema_from_hdmf_class(TimeSeries)
        metadata_schema["properties"]["Behavior"].update(
            required=["TimeSeries", "TimeIntervals"],
            properties=dict(
                TimeSeries=dict(
                    type="array",
                    minItems=1,
                    items=time_series_schema,
                ),
                TimeIntervals=dict(
                    type="object",
                    required=["name", "description"],
                    properties=dict(
                        name=dict(type="string"),
                        description=dict(type="string"),
                    ),
                ),
            ),
        )
        return metadata_schema

    def get_metadata(self):
        metadata = super().get_metadata()

        metadata["Behavior"] = dict(
            TimeSeries=[
                dict(
                    name="AngularVelocity",
                    description="The angular velocity from yaw (rotational) velocity converted to radians/s.",
                    unit="radians/s",
                ),
                dict(
                    name="Velocity",
                    description="Velocity for the roll and pitch (x, y) measured in m/s.",
                    unit="m/s",
                ),
            ],
            TimeIntervals=dict(
                name="TimeIntervals",
                description="Mice were presented with either visual (blue LED) or auditory (12 kHz tone) stimuli at random intervals (4–40 s). For experiments with water reward delivery, a water spout mounted on a post delivered water rewards (9 μL, Figure 1B) at random time intervals (randomly drawn from a 5-30s uniform distribution) through a water spout and solenoid valve gated electronically. Licking was monitored by a capacitive touch circuit connected to the spout.",
            ),
        )

        return metadata

    def add_velocity_signals(
        self,
        nwbfile: NWBFile,
        metadata: dict,
        ball_diameter_in_meters: float = None,
        stub_test: Optional[bool] = False,
    ) -> None:
        """
        Add the velocity signals (yaw (z) velocity and the roll and pitch (x, y)) to the NWBFile.
        The yaw velocity is converted to radians/s using the calculation provided from the Howe Lab.
        The roll and pitch velocities are in m/s.

        Parameters
        ----------
        nwbfile : NWBFile
            The NWBFile to which the velocity signals will be added.
        metadata : dict
            Metadata for the velocity signals.
        ball_diameter_in_meters : float, optional
            The diameter of the ball in meters, optional.
            Used to convert the yaw velocity from m/s to radians/s, when not specified default value is 0.2032.
            Reference: https://zenodo.org/records/10272874 from ball2xy.m
        stub_test : bool, optional
            Whether to run a stub test, by default False.
        """

        end_frame = 6000 if stub_test else None

        behavior_metadata = metadata["Behavior"]
        time_series_metadata = behavior_metadata["TimeSeries"]

        behavior_data, timestamps = self._get_behavior_data_with_timestamps()
        timestamps = timestamps[:end_frame]

        behavior = get_module(
            nwbfile,
            name="behavior",
            description="Contains the velocity signals from two optical mouse sensors (Logitech G203 mice with hard plastic shells removed).",
        )

        # ballYaw is in m/s convert to radians/s using their code
        # https://zenodo.org/records/10272874 ball2xy.m
        angular_velocity_metadata = time_series_metadata[0]
        yaw_in_meters = behavior_data["ballYaw"][:end_frame]
        ball_diameter_in_meters = ball_diameter_in_meters or 0.2032
        yaw_in_radians = yaw_in_meters / (np.pi * ball_diameter_in_meters) * 2 * np.pi

        velocity_z = TimeSeries(
            **angular_velocity_metadata,
            data=yaw_in_radians,
            timestamps=timestamps,
        )
        behavior.add(velocity_z)

        velocity_metadata = time_series_metadata[1]
        velocity_in_meters = np.column_stack((behavior_data["ballRoll"], behavior_data["ballPitch"]))
        velocity_in_meters = velocity_in_meters[:end_frame]
        velocity_xy = TimeSeries(
            **velocity_metadata,
            data=velocity_in_meters,
            timestamps=velocity_z,
        )
        behavior.add(velocity_xy)

    def add_virmen_signals(self, nwbfile: NWBFile, stub_test: Optional[bool] = False) -> None:
        """
        Add the variables of the ViRMEn task to the NWBFile, for the sessions that were run in ViRMEn.

        The behavior file holds the average of each variable over the samples of the frame.
        """
        end_frame = 6000 if stub_test else None
        behavior_data, timestamps = self._get_behavior_data_with_timestamps()

        virmen_time_series_metadata = dict(
            virmen_trial=dict(name="VirmenTrial", description="The number of the trial of the ViRMEn task."),
            virmen_phase=dict(
                name="VirmenPhase", description="The number of the phase of the trial in the ViRMEn task."
            ),
            virmen_world=dict(name="VirmenWorld", description="The identifier of the ViRMEn world that was shown."),
            virmen_trialITI=dict(
                name="VirmenTrialITI", description="The inter-trial interval of the trial in the ViRMEn task.", unit="s"
            ),
            virmen_taskTimer=dict(
                name="VirmenTaskTimer", description="The timer of the ViRMEn task ('virmen_taskTimer').", unit="s"
            ),
            virmen_viewAngle=dict(
                name="VirmenViewAngle", description="The view angle in the ViRMEn world ('virmen_viewAngle')."
            ),
        )
        if not any(name in behavior_data for name in virmen_time_series_metadata):
            return

        behavior = get_module(nwbfile, name="behavior")
        velocity_time_series = behavior["AngularVelocity"]
        for source_name, time_series_metadata in virmen_time_series_metadata.items():
            if source_name not in behavior_data:
                continue
            description = (
                f"{time_series_metadata['description']} The values are the '{source_name}' variable of the behavior "
                "file, which is the average over the samples of each frame, so the frames at a change hold "
                "intermediate values."
            )
            behavior.add(
                TimeSeries(
                    name=time_series_metadata["name"],
                    description=description,
                    data=np.asarray(behavior_data[source_name], dtype="float64")[:end_frame],
                    unit=time_series_metadata.get("unit", "n.a."),
                    timestamps=velocity_time_series,
                )
            )

    def add_binary_signals(self, nwbfile: NWBFile, metadata: dict):
        """
        Add the binary signals (licking, light, tone, and reward delivery) to the NWBFile.
        The onset and offset times are determined by the changes in the binary signals.
        # Reference for calculation: https://zenodo.org/records/10272874 salientStim_getTrialTimes.m
        """
        behavior_data, timestamps = self._get_behavior_data_with_timestamps()

        events_metadata = metadata["Behavior"]["TimeIntervals"]

        event_name_mapping = dict(
            stimulus_led="Light",
            stimulus_led2="Light",
            stimulus_sound="Tone",
            stimulus_sound1="Tone1",
            stimulus_sound2="Tone2",
            squareSwitch="OptogeneticStimulation",
            lick="Lick",
            reward="Reward",
        )

        event_dfs = []
        for event_name in event_name_mapping.keys():
            if event_name not in behavior_data:
                continue

            event_data = behavior_data[event_name].astype(int)

            # Find the indices where stimulus_led changes from 0 to 1 (stimulus on)
            stim_on = np.where(np.diff(event_data) == 1)[0] + 1
            if not len(stim_on):
                continue

            # Find the indices where stimulus_led changes from 1 to 0 (stimulus off)
            stim_off = np.where(np.diff(event_data) == -1)[0] + 1

            # Sort the indices to ensure they are in order
            stim_on = sorted(stim_on)
            stim_off = sorted(stim_off)

            # Adjust for mismatches: an event that is on at the start or at the end of the file is not complete
            if len(stim_off) and stim_off[0] < stim_on[0]:
                stim_off = stim_off[1:]
            if not len(stim_off) or stim_on[-1] > stim_off[-1]:
                stim_on = stim_on[:-1]
            if not len(stim_on):
                continue

            event_dfs.append(
                pd.DataFrame(
                    {
                        "start_time": timestamps[stim_on],
                        "stop_time": timestamps[stim_off],
                        "event_type": event_name_mapping[event_name],
                    }
                )
            )

        if not len(event_dfs):
            return

        events = TimeIntervals(**events_metadata)
        events.add_column(
            name="event_type",
            description=(
                "The type of event: 'Lick', 'Reward', 'Light', 'Tone' (or 'Tone1' and 'Tone2' in the sessions with "
                "two sound channels, named after the 'stimulus_sound1' and 'stimulus_sound2' channels of the "
                "behavior file) and 'OptogeneticStimulation' (the 'squareSwitch' channel that gates the laser). "
                "The start and stop times of 'OptogeneticStimulation' are those of the gate signal, which can stay "
                "high for longer than the laser stimulation itself (1 s in Vu et al. 2024), so they are not a "
                "record of the laser output. "
                "The 'Tone' times are the edges of the sound trigger channel and are not shifted. The analysis code of "
                "Vu et al. 2024 (doi:10.5281/zenodo.10272874, e.g. Fig04/general_functions/sal_stim_glm.m, 'tone lag') "
                "moves the tone onsets later by 11 imaging frames at 30 Hz, and by 6 frames at 18 Hz, before analysis."
            ),
        )

        event_df = pd.concat(event_dfs)
        event_df = event_df.sort_values(by="start_time")
        event_df = event_df.reset_index(drop=True)
        for row_ind, row in event_df.iterrows():
            events.add_interval(
                start_time=row["start_time"],
                stop_time=row["stop_time"],
                event_type=row["event_type"],
                id=row_ind,
            )

        behavior = get_module(nwbfile, name="behavior")
        behavior.add(events)

    def add_to_nwbfile(
        self,
        nwbfile: NWBFile,
        metadata: dict,
        stub_test: Optional[bool] = False,
        ball_diameter_in_meters: Optional[float] = None,
    ) -> None:

        self.add_velocity_signals(
            nwbfile=nwbfile,
            metadata=metadata,
            stub_test=stub_test,
            ball_diameter_in_meters=ball_diameter_in_meters,
        )
        self.add_virmen_signals(nwbfile=nwbfile, stub_test=stub_test)
        self.add_binary_signals(nwbfile=nwbfile, metadata=metadata)
