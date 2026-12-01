import logging
import os
import rsgispy.imagecalc.fill

from pbprocesstools.pbpt_q_process import PBPTQProcessTool

logger = logging.getLogger(__name__)


class ProcessCmd(PBPTQProcessTool):
    def __init__(self):
        super().__init__(cmd_name="perform_analysis.py", descript=None)

    def do_processing(self, **kwargs):
        rsgispy.imagecalc.fill.sample_knn_external_pixels(
            in_fill_img=self.params["ls_img"],
            in_values_img=self.params["agb_img"],
            fill_bands=[1, 2, 3, 4, 5, 6],
            dist_bands=[1],
            fill_cols=[
                "ls_blue",
                "ls_green",
                "ls_red",
                "ls_nir",
                "ls_swir1",
                "ls_swir2",
            ],
            dist_cols=["agb"],
            sample_method="histogram",
            n_samples=10000,
            samples_per_bin=None,
            pxl_n_sample=10,
            grid_step=None,
            hist_band=None,
            hist_weighting="equal",
            n_bins=None,
            bin_size=None,
            integer_bins=False,
            val_range=None,
            in_msk_img=self.params["gmw_ext_img"],
            img_msk_val=1,
            fill_no_data=None,
            values_no_data=None,
            include_xy=False,
            rnd_seed=42,
            out_file=self.params["out_data_file"],
            out_format="parquet",
            use_pbar=True,
        )

    def required_fields(self, **kwargs):
        return [
            "ls_img",
            "agb_img",
            "gmw_ext_img",
            "out_data_file",
        ]

    def outputs_present(self, **kwargs):
        # Supported check_files types: gdal_image, gdal_vector, hdf5,
        # file (checks present), and filesize (checks present and size > 0).
        files_dict = dict()
        files_dict[self.params["out_data_file"]] = "filesize"
        return self.check_files(files_dict)

    def remove_outputs(self, **kwargs):
        if os.path.exists(self.params["out_data_file"]):
            os.remove(self.params["out_data_file"])


if __name__ == "__main__":
    ProcessCmd().std_run()
