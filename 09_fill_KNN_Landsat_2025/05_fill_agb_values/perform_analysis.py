import logging
import os

import rsgispy.imagecalc.maths
import rsgispy.imageutils.stats
import numpy as np
import rsgispy
import rsgispy.imagecalc.fill as ic_fill
from rsgispy.imageprocess import (
    BandMathOp,
    DiskSink,
    MemorySink,
    RasterSource,
    TileGraph,
)

import pandas

from pbprocesstools.pbpt_q_process import PBPTQProcessTool

logger = logging.getLogger(__name__)


class ProcessCmd(PBPTQProcessTool):
    def __init__(self):
        super().__init__(cmd_name="perform_analysis.py", descript=None)

    def do_processing(self, **kwargs):
        fill_smpls_df = pandas.read_parquet(self.params["fill_smpls_file"])
        fill_smpls_df["agb"] = fill_smpls_df["agb"].clip(lower=0)
        fill_smpls_df = fill_smpls_df[fill_smpls_df["agb"] > 0]
        fill_smpls_df = fill_smpls_df[fill_smpls_df["agb"] < 1000]

        if not os.path.exists(self.params["ls_img"]):
            # Fill with average from samples.
            mean_agb = fill_smpls_df["agb"].mean()
            band_defns = [
                rsgispy.imagecalc.maths.BandDefn(band_name='fill', input_img=self.params["fill_msk_img"], img_band=1),
            ]
            rsgispy.imagecalc.maths.band_maths(
                    output_img=self.params["out_agb_img"],
                    exp=f'fill==1?{mean_agb}:0.0',
                    band_defs=band_defns,
                    gdalformat='GTIFF',
                    datatype=rsgispy.TYPE_32FLOAT,
            )
        else:
            if not os.path.exists(self.params["agb_img"]):
                rsgispy.imageutils.blank.create_copy_img(self.params["fill_msk_img"], self.params["agb_img"],
                                                         n_bands=1,
                                                         pxl_val=0.0,
                                                         gdalformat='GTIFF',
                                                         datatype=None,
                                                         no_data_val=None,
                                                         calc_stats=False, use_pbar=False,
                                                         creation_opts=None)
            agb_img = self.params["agb_img"]
            landsat_img = self.params["ls_img"] # 6-band Landsat SR (Blue, Green, Red, NIR, SWIR1, SWIR2)
            mangrove_msk_img = self.params["gmw_ext25_img"]
            fill_img = self.params["fill_msk_img"]
            out_agb_img = self.params["out_agb_img"]

            landsat_cols = ["ls_blue",
                "ls_green",
                "ls_red",
                "ls_nir",
                "ls_swir1",
                "ls_swir2"]

            # 1. Define lazy tiled sources (all rasters must share the same grid/CRS)
            agb_src = RasterSource(agb_img, bands=1, dtype=np.float32, nodata=-9999.0)
            landsat_src = RasterSource(landsat_img, bands=[1, 2, 3, 4, 5, 6], dtype=np.float32)
            mng_msk = RasterSource(mangrove_msk_img, bands=1, dtype=np.uint8)
            fill_msk = RasterSource(fill_img, bands=1, dtype=np.uint8)

            # 2. In-memory feature-space KNN fill using Landsat predictors
            filled_agb = ic_fill.calc_fill_regions_external_knn_node(
                    source=agb_src,
                    values_source=landsat_src,
                    ref_df=fill_smpls_df,
                    fill_cols=["agb"],
                    dist_cols=landsat_cols,
                    fill_regions_source=fill_msk,
                    fill_region_val=1,
                    k=5,
                    summary=rsgispy.SUMTYPE_MEAN,
                    distance_weighted=True,
                    normalise_dist=True,
                    out_dtype=np.float32,
                    no_data_val=-9999.0,
            )

            # 5. In-memory band maths: mask to mangrove extent (msk == 1) and clip AGB to [5, 900] Mg/ha
            #    (nodata=-9999.0 preserves unfilled nodata pixels where Landsat predictors were invalid).
            agb_masked_clipped = BandMathOp(
                    {"agb": filled_agb, "msk": mng_msk},
                    "(msk == 1) ? min(max(agb, 5.0), 900.0) : -9999.0",
                    nodata=-9999.0,
                    name="mask_and_clip_agb",
            )

            # 6. Stream to disk (and/or MemorySink) in parallel across tiles
            sink_disk = DiskSink(
                    agb_masked_clipped,
                    out_agb_img,
                    datatype=rsgispy.TYPE_32FLOAT,
                    nodata=-9999.0,
                    band_names=["agb"],
                    calc_stats=True,
                    creation_opts={"TILED": "YES", "COMPRESS": "DEFLATE"},
            )
            # Optional: also collect in memory with MemorySink(agb_masked_clipped, name="agb")
            TileGraph(sink_disk).run(n_jobs=1, use_pbar=True)

        rsgispy.imageutils.stats.pop_img_stats(
            self.params["out_agb_img"],
            no_data_val=None,
            calc_pyramids=True,
            ignore_cog=False,
            use_approx=False,
            use_pbar=True,
            use_multi_core_pyramids=False,
            n_cores=1,
            tile_size=1024,
        )

    def required_fields(self, **kwargs):
        return [
            "ls_img",
            "agb_img",
            "gmw_ext25_img",
            "fill_msk_img",
            "fill_smpls_file",
            "out_agb_img",
        ]

    def outputs_present(self, **kwargs):
        # Supported check_files types: gdal_image, gdal_vector, hdf5,
        # file (checks present), and filesize (checks present and size > 0).
        files_dict = dict()
        files_dict[self.params["out_agb_img"]] = "gdal_image"
        return self.check_files(files_dict)

    def remove_outputs(self, **kwargs):
        if os.path.exists(self.params["out_agb_img"]):
            os.remove(self.params["out_agb_img"])


if __name__ == "__main__":
    ProcessCmd().std_run()
