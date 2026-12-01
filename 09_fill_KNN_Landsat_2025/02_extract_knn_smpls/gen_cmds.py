import glob
import logging
import os

from pbprocesstools.pbpt_q_process import PBPTGenQProcessToolCmds

logger = logging.getLogger(__name__)


class GenCmds(PBPTGenQProcessToolCmds):
    def gen_command_info(self, **kwargs):
        # Create output directory if it doesn't exist.
        os.makedirs(kwargs["out_dir"], exist_ok=True)

        # Get the list of input images
        ref_imgs = glob.glob(kwargs["ref_imgs"])

        # Loop through the reference images to create the jobs
        for ref_img in ref_imgs:
            basename = self.get_file_basename(ref_img).replace("_reference", "")
            ls_img = os.path.join(kwargs["landsat_dir"], f"{basename}_landsat_2025.tif")
            agb_img = os.path.join(kwargs["agb_dir"], f"{basename}_srtm_gmw_agb.tif")
            if os.path.exists(ls_img) and os.path.exists(agb_img):
                gmw_ext_img = os.path.join(
                    kwargs["gmw_ext_dir"], f"{basename}_gmw_v4112_2000.tif"
                )

                out_data_file = os.path.join(kwargs["out_dir"], f"{basename}.parquet")
                if not os.path.exists(out_data_file):
                    c_dict = dict()
                    c_dict["ls_img"] = ls_img
                    c_dict["agb_img"] = agb_img
                    c_dict["gmw_ext_img"] = gmw_ext_img
                    c_dict["out_data_file"] = out_data_file
                    self.params.append(c_dict)

    def run_gen_commands(self):
        self.gen_command_info(
            ref_imgs="../../08_fill_2025/00_ref_imgs/*.tif",
            agb_dir="/bigdata/GlobalMangroveWatch/gmw_blue_carbon_v4_ext/simard_srtm_agb/data/gmw_srtm_mangrove_agb/gmw_v4112_2000_agb",
            landsat_dir="/bigdata/GlobalMangroveWatch/gmw_blue_carbon_v4_ext/simard_srtm_agb/data/landsat/landsat_2025",
            gmw_ext_dir="/bigdata/GlobalMangroveWatch/gmw_blue_carbon_v4_ext/simard_srtm_agb/data/gmw/gmw_v4112_2000_all_ref_tiles_rasters",
            out_dir="/bigdata/GlobalMangroveWatch/gmw_blue_carbon_v4_ext/simard_srtm_agb/data/agb_fill_intermeditates/extracted_tile_smpls",
        )

        # Pass --append to insert only new jobs or --dry-run to preview.
        self.pop_params_db()

        self.create_shell_exe(
            run_script="run_exe_analysis.sh",
            cmds_sh_file="pbpt_cmds_lst.sh",
            n_cores=60,
            db_info_file="pbpt_lcl_db_info.json",
        )


if __name__ == "__main__":
    script_dir = os.path.dirname(os.path.abspath(__file__))
    py_script = os.path.join(script_dir, "perform_analysis.py")

    script_cmd = f"python {py_script}"

    process_tools_mod = "perform_analysis"
    process_tools_cls = "ProcessCmd"

    # Uses db_conn_file if given; otherwise reads PBPT_DB_CONN_STR from environment.
    create_tools = GenCmds(
        cmd=script_cmd,
        db_conn_file="/home/pfb/.pbpt_db_conn.txt",
        process_tools_mod=process_tools_mod,
        process_tools_cls=process_tools_cls,
        db_table_name="blue_carbon_v4",
        db_schema=None,
    )
    create_tools.parse_cmds()
