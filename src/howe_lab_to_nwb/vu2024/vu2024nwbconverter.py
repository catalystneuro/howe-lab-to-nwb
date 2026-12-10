"""Primary NWBConverter class for this dataset."""
from typing import Optional

import numpy as np

from neuroconv import NWBConverter
from neuroconv.datainterfaces import VideoInterface
from neuroconv.tools import get_module
from neuroconv.tools.signal_processing import get_rising_frames_from_ttl
from pymatreader import read_mat
from pynwb import NWBFile
from pynwb.image import ImageSeries

from howe_lab_to_nwb.vu2024.utils.alignment import get_first_frame_time
from howe_lab_to_nwb.vu2024.interfaces import (
    CxdImagingInterface,
    Vu2024FiberPhotometryInterface,
    Vu2024BehaviorInterface,
    Vu2024SegmentationInterface,
    Vu2024TiffImagingInterface,
)


class Vu2024NWBConverter(NWBConverter):
    """Primary conversion class for the Vu 2024 fiber photometry dataset."""

    aligned = False

    # The cameras recorded 30 frames per second in the sessions with frame pulses, whatever the header of the video
    # file says (40 in some sessions), so this rate is given to the videos that have no frame pulses.
    unsynchronized_video_rate = 30.0
    unsynchronized_video_description = (
        "Video recorded by camera. The behavior recording holds no frame pulses of this camera, so the video cannot be "
        "aligned to the other data of the session and the starting time is NaN (unknown). The rate of 30 frames per "
        "second is nominal: it is the rate measured from the frame pulses of the cameras in the other sessions and "
        "agrees with the number of frames over the length of the session, while the header of the video file states "
        "another rate."
    )

    data_interface_classes = dict(
        Imaging=CxdImagingInterface,
        ProcessedImaging=Vu2024TiffImagingInterface,
        FiberPhotometry=Vu2024FiberPhotometryInterface,
        Behavior=Vu2024BehaviorInterface,
        Segmentation=Vu2024SegmentationInterface,
        Video1=VideoInterface,
        Video2=VideoInterface,
    )

    def get_metadata_schema(self) -> dict:

        metadata_schema = super().get_metadata_schema()
        # To allow FiberPhotometry in Ophys metadata
        metadata_schema["properties"]["Ophys"].update(
            additionalProperties=True,
        )

        return metadata_schema

    def temporally_align_data_interfaces(self, behavior_starting_time: Optional[float] = None) -> None:
        """
        Place the frame times of the imaging file on the clock of the behavior recording.

        Parameters
        ----------
        behavior_starting_time : float, optional
            The time of the first sample of the processed behavior file that belongs to the imaging file.
            If None, it is read from the behavior interface.
        """
        if self.aligned:
            return
        imaging = self.data_interface_objects["Imaging"]
        fiber_photometry = self.data_interface_objects["FiberPhotometry"]

        if behavior_starting_time is None:
            if "Behavior" not in self.data_interface_objects:
                raise ValueError("Either the behavior interface or 'behavior_starting_time' must be provided.")
            behavior_starting_time = self.data_interface_objects["Behavior"].get_timestamps()[0]

        # The time of the first extracted frame, from the frame pulses of the camera in the behavior recording.
        frame_indices = imaging.source_data.get("frame_indices")
        first_frame_time = get_first_frame_time(
            frame_pulse_times=fiber_photometry.get_original_timestamps(),
            behavior_starting_time=behavior_starting_time,
            num_frames_in_file=imaging.imaging_extractor.get_num_frames_in_file(),
            first_frame_index=0 if frame_indices is None else frame_indices[0],
        )

        # The frame times from the .cxd file do not start at zero when only a selection of the frames is extracted,
        # so the times are shifted to place the first extracted frame at its time in the behavior recording.
        imaging_timestamps = imaging.get_timestamps()
        imaging.set_aligned_timestamps(aligned_timestamps=imaging_timestamps - imaging_timestamps[0] + first_frame_time)

        # Use the aligned timestamps to override the timestamps in the fiber photometry data
        aligned_timestamps = imaging.get_timestamps()
        fiber_photometry.set_aligned_timestamps(aligned_timestamps=aligned_timestamps)

        if "ProcessedImaging" in self.data_interface_objects:
            processed_imaging = self.data_interface_objects["ProcessedImaging"]
            processed_imaging.set_aligned_timestamps(aligned_timestamps=aligned_timestamps)

        self.unsynchronized_video_keys = []
        video_keys = [key for key in self.data_interface_objects if "Video" in key]
        for video_key in video_keys:
            video_interface = self.data_interface_objects[video_key]
            video_file_path = video_interface.source_data["file_paths"][0]
            if any(part in video_file_path for part in ["body", "top", "video1"]):
                ttl_stream_name = "ttlIn3"
            elif any(part in video_file_path for part in ["lick", "face", "side", "video2"]):
                ttl_stream_name = "ttlIn4"
            else:
                raise ValueError(f"Could not determine TTL stream for video file {video_file_path}.")

            ttl_file_path = fiber_photometry.source_data["ttl_file_path"]
            ttl_data = read_mat(filename=ttl_file_path)
            rising_frames = get_rising_frames_from_ttl(trace=ttl_data[ttl_stream_name])
            video_timestamps = ttl_data["timestamp"][rising_frames]
            if len(video_timestamps) == 0:
                # Without frame pulses the video cannot be aligned, see 'add_unsynchronized_video'.
                self.unsynchronized_video_keys.append(video_key)
                continue
            if len(video_timestamps) > len(aligned_timestamps):
                video_timestamps = video_timestamps[: len(aligned_timestamps)]
            video_interface.set_aligned_timestamps(aligned_timestamps=[video_timestamps])

        self.aligned = True

    def add_to_nwbfile(
        self,
        nwbfile: NWBFile,
        metadata,
        conversion_options: Optional[dict] = None,
        behavior_starting_time: Optional[float] = None,
    ) -> None:
        self.temporally_align_data_interfaces(behavior_starting_time=behavior_starting_time)
        for video_key in self.unsynchronized_video_keys:
            video_interface = self.data_interface_objects.pop(video_key)
            self.add_unsynchronized_video(
                nwbfile=nwbfile,
                file_path=video_interface.source_data["file_paths"][0],
                name=metadata["Behavior"][video_key][0]["name"],
            )
        # set custom description for the 'ophys' processing module
        _ = get_module(
            nwbfile=nwbfile, name="ophys", description="Constains the processed imaging and fiber photometry data."
        )
        return super().add_to_nwbfile(nwbfile=nwbfile, metadata=metadata, conversion_options=conversion_options)

    def add_unsynchronized_video(self, nwbfile: NWBFile, file_path: str, name: str) -> None:
        """Add a video without frame pulses as an external file with a nominal rate and an unknown starting time."""
        image_series = ImageSeries(
            name=name,
            description=self.unsynchronized_video_description,
            unit="Frames",
            format="external",
            external_file=[file_path],
            starting_frame=[0],
            starting_time=np.nan,
            rate=self.unsynchronized_video_rate,
        )
        nwbfile.add_acquisition(image_series)
