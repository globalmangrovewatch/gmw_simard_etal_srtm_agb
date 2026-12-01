import logging
import os
import rsgispy.imageutils.warp

from pbprocesstools.pbpt_q_process import PBPTQProcessTool

logger = logging.getLogger(__name__)


class ProcessCmd(PBPTQProcessTool):
    def __init__(self):
        super().__init__(cmd_name="perform_analysis.py", descript=None)

    def do_processing(self, **kwargs):
        # Access job input parameters via self.params, e.g. self.params["ref_img"]
        rsgispy.imageutils.warp.resample_img_to_match(
            in_ref_img=self.params["ref_img"],
            in_process_img=self.params["ls_img"],
            output_img=self.params["out_ls_img"],
            interp_method=rsgispy.INTERP_NEAREST_NEIGHBOUR,
            multicore=False,
            gdalformat="GTIFF",
            datatype=None,
            no_data_val=None,
            calc_stats=True,
            use_pbar=True,
            creation_opts=None,
        )

    def required_fields(self, **kwargs):
        return [
            "ref_img",
            "ls_img",
            "out_ls_img",
        ]

    def outputs_present(self, **kwargs):
        # Supported check_files types: gdal_image, gdal_vector, hdf5,
        # file (checks present), and filesize (checks present and size > 0).
        files_dict = dict()
        files_dict[self.params["out_ls_img"]] = "gdal_image"
        return self.check_files(files_dict)

    def remove_outputs(self, **kwargs):
        if os.path.exists(self.params["out_ls_img"]):
            os.remove(self.params["out_ls_img"])


if __name__ == "__main__":
    ProcessCmd().std_run()
