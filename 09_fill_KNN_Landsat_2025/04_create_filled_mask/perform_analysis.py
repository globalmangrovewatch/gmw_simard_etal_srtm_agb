import logging
import os

import rsgispy
import rsgispy.imagecalc.maths

from pbprocesstools.pbpt_q_process import PBPTQProcessTool

logger = logging.getLogger(__name__)


class ProcessCmd(PBPTQProcessTool):
    def __init__(self):
        super().__init__(cmd_name="perform_analysis.py", descript=None)

    def do_processing(self, **kwargs):
        print("** Implemented your analysis here **")
        if os.path.exists(self.params["agb_img"]):
            band_defns = [
                rsgispy.imagecalc.maths.BandDefn(band_name="agb", input_img=self.params["agb_img"],
                                                 img_band=1),
                rsgispy.imagecalc.maths.BandDefn(band_name="mng00", input_img=self.params["gmw_ext00_img"],
                                                 img_band=1),
                rsgispy.imagecalc.maths.BandDefn(band_name="mng25",
                                                 input_img=self.params["gmw_ext25_img"],
                                                 img_band=1),
            ]
            exp = "(mng25 == 1) && (mng00 == 0)? 1 : (mng25 == 1) && (agb < 5)? 1 : 0"
        else:
            band_defns = [
                rsgispy.imagecalc.maths.BandDefn(band_name="mng25",
                                                 input_img=self.params["gmw_ext25_img"],
                                                 img_band=1),
            ]
            exp = "(mng25 == 1) ? 1 : 0"

        rsgispy.imagecalc.maths.band_maths(self.params["out_msk_img"], exp, band_defns,
                                               exp_band_name=False, output_exists=False,
                                               gdalformat='GTIFF', datatype=rsgispy.TYPE_8UINT,
                                               use_pbar=True, creation_opts=None,
                                               band_names=None, no_data_val=None,
                                               calc_stats=False)

        rsgispy.imageutils.stats.pop_thmt_img_stats(self.params["out_msk_img"], add_clr_tab=True,
                                                        calc_pyramids=True,
                                                        ignore_zero=True, use_pbar=True,
                                                        use_multi_core_pyramids=False,
                                                        n_cores=1, tile_size=1024,
                                                        ignore_cog=False)

    def required_fields(self, **kwargs):
        return [
            "ref_img",
            "agb_img",
            "gmw_ext00_img",
            "gmw_ext25_img",
            "out_msk_img",
        ]

    def outputs_present(self, **kwargs):
        # Supported check_files types: gdal_image, gdal_vector, hdf5,
        # file (checks present), and filesize (checks present and size > 0).
        files_dict = dict()
        files_dict[self.params["out_msk_img"]] = "gdal_image"
        return self.check_files(files_dict)

    def remove_outputs(self, **kwargs):
        if os.path.exists(self.params["out_msk_img"]):
            os.remove(self.params["out_msk_img"])


if __name__ == "__main__":
    ProcessCmd().std_run()
