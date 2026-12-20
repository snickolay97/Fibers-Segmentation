import tempfile,unittest,json
from pathlib import Path
import numpy as np
import cv2
from src.app_settings import PipelineSettings, SettingsValidationError
from src.block2_slicer import SmartSlicer
from src.tile_scale import scale_metadata,fixed_canvas,output_to_source,measurement_factors
from src import config
from src.partition_geometry import connected_components_striped


class StraightSearchTests(unittest.TestCase):
    def test_factory_trials_keep_original_offsets(self):
        slicer = SmartSlicer(settings=PipelineSettings.from_dict({'target_size': 1500}))
        self.assertEqual(slicer._straight_offsets, list(range(1125, 374, -22)))
        self.assertEqual(slicer.straight_shift_right, 0)

    def test_explicit_limits_try_exact_offsets_and_find_corridors(self):
        for left, right, corridor, expected in ((5, 0, (145, 148), 146), (0, 5, (197, 200), 198)):
            with self.subTest(left=left, right=right):
                slicer = SmartSlicer(settings=PipelineSettings(target_size=200, min_corridor_width=3,
                    straight_shift_left=left, straight_shift_right=right))
                slicer.search_stats = dict(edge=0, corridor=0, dijkstra=0, deferred=0)
                block = np.ones((8, 200), dtype=np.uint8)
                block[:, corridor[0]:corridor[1]] = 0
                np.testing.assert_array_equal(slicer._boundary(block), np.full(8, expected))
                self.assertEqual(slicer.search_stats['corridor'], 1)

    def test_manual_window_end_changes_rightward_reach(self):
        settings = PipelineSettings(target_size=1500, search_window_end=1400,
                                    straight_shift_left=0, straight_shift_right=100)
        slicer = SmartSlicer(settings=settings)
        self.assertEqual((slicer.base_step, slicer.max_step), (1125, 1400))
        self.assertEqual(slicer._straight_offsets, [1125, 1147, 1169, 1191, 1213, 1225])
        slicer.search_stats = dict(edge=0, corridor=0, dijkstra=0, deferred=0)
        block = np.ones((8, 1500), dtype=np.uint8)
        # Only the final shifted window exposes enough of this corridor.
        block[:, 1493:] = 0
        np.testing.assert_array_equal(slicer._boundary(block), np.full(8, 1496))
        self.assertEqual(slicer.search_stats['corridor'], 1)

    def test_manual_window_end_must_fit_the_initial_window(self):
        for end in (1125, 1501, True, 1400.0):
            with self.subTest(end=end), self.assertRaises(SettingsValidationError):
                PipelineSettings(search_window_end=end).validate()
        with self.assertRaises(SettingsValidationError):
            PipelineSettings(search_window_end=1400, straight_shift_right=101).validate()

    def test_dijkstra_keeps_the_nominal_window_after_straight_trials(self):
        slicer = SmartSlicer(settings=PipelineSettings(target_size=200, min_corridor_width=3,
            straight_shift_left=5, straight_shift_right=5))
        self.assertEqual(slicer._straight_offsets, [150, 147, 153, 145, 155])
        slicer.search_stats = dict(edge=0, corridor=0, dijkstra=0, deferred=0)
        block = np.ones((8, 200), dtype=np.uint8)
        block[np.arange(8), np.arange(155, 163)] = 0
        np.testing.assert_array_equal(slicer._boundary(block), np.arange(155, 163))
        self.assertEqual(slicer.search_stats['dijkstra'], 1)

    def test_shifts_cannot_go_beyond_tile_or_minimum_offset(self):
        for values in ({'straight_shift_left': 101}, {'straight_shift_right': 6},
                       {'straight_shift_left': -1}, {'straight_shift_right': None}):
            with self.subTest(values=values), self.assertRaises(SettingsValidationError):
                PipelineSettings.from_dict({'target_size': 200, **values})


class ScaleTests(unittest.TestCase):
    def test_4000_to_2000(self):
        tr=scale_metadata(4000,4000,2000)
        self.assertEqual(tr['source_pixels_per_output_pixel'],2)
        self.assertEqual(tr['source_area_per_output_pixel'],4)
        rec={'transform':tr,'x1':100,'y1':200}
        np.testing.assert_allclose(output_to_source([[10,20]],rec,True),[[120,240]])
        np.testing.assert_allclose(output_to_source([[10,20]],rec,pixel_centers=True),[[20.5,40.5]])
        self.assertAlmostEqual(measurement_factors(rec,.4)['um_per_output_pixel'],.8)

    def test_rectangular_crop_is_isotropic(self):
        tr=scale_metadata(60,120,50)
        self.assertEqual(tr['padding_native_ltrb'],[0,0,0,60])
        im=np.full((60,120),160,np.uint8)
        output=fixed_canvas(im,tr)
        self.assertEqual(output.shape,(50,50))
        self.assertTrue(np.all(output[:25]==160));self.assertTrue(np.all(output[25:]==0))
        self.assertEqual(tr['source_pixels_per_output_pixel'],2.4)

    def test_intact_component_keeps_existing_owner(self):
        mask=np.zeros((20,20),np.uint8);mask[7:10,12:15]=1
        labels=np.zeros(mask.shape,np.int32);stats=connected_components_striped(mask,labels)
        owners=np.ones(mask.shape,np.int32);owners[:,10:]=2
        records=[dict(id=1,x1=0,y1=0,x2=20,y2=20),dict(id=2,x1=0,y1=0,x2=20,y2=20)]
        result=SmartSlicer()._allocate_components(labels,stats,owners,records)
        self.assertTrue(np.all(owners[mask>0]==2));self.assertEqual(result['reassigned_components'],0)

    def test_fixed_export_native_and_reconstruction(self):
        from src.overview_reconstructor import HighResOverviewReconstructor
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);out=root/config.OUTPUT_DIR/'sample';rawout=root/config.RAW_OUTPUT_DIR/'sample'
            raw=np.arange(9000,dtype=np.uint8).reshape(75,120);mask=np.ones_like(raw)
            s=SmartSlicer(enable_animation=False,target_size=64,margin_start=45,margin_end=60,min_margin_limit=18,dynamic_step=3)
            old=config.OVERVIEW_MAP_SIZE;config.OVERVIEW_MAP_SIZE=120
            try:r=s.slice(raw,raw,mask,'sample',out,rawout)
            finally:config.OVERVIEW_MAP_SIZE=old
            self.assertTrue(r['parameters']['straight_shift_left_automatic'])
            rec=r['tiles'][0]
            self.assertEqual(cv2.imread(str(out/rec['filename']),0).shape,(64,64))
            np.testing.assert_array_equal(cv2.imread(str(out/rec['native_filename']),0),raw)
            path=HighResOverviewReconstructor(root).reconstruct('sample',120)
            self.assertTrue(Path(path).exists())

    def test_polygon_mapping_and_padding(self):
        from src.block3_feature_extractor import TopologicalFeatureExtractor
        with tempfile.TemporaryDirectory() as work:
            p=Path(work)/'label.txt';p.write_text('0 0.1 0.2 0.3 0.2 0.3 0.4\n')
            polygon=TopologicalFeatureExtractor._parse_yolo(str(p),4000,4000)[0][1]
            np.testing.assert_array_equal(polygon[:,0],[[400,800],[1200,800],[1200,1600]])
            p.write_text('0 0.1 0.2 0.3 0.4\n')
            with self.assertRaises(ValueError):TopologicalFeatureExtractor._parse_yolo(str(p),4000,4000)

    def test_feature_extraction_uses_native_pixels(self):
        from src.block3_feature_extractor import TopologicalFeatureExtractor
        import pandas as pd
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);dataset=root/'images';labels=root/'labels';out=root/'features'
            (dataset/'native').mkdir(parents=True);(dataset/'overview').mkdir();labels.mkdir()
            native=np.zeros((64,64),np.uint8);native[20:44,20:44]=100
            cv2.imwrite(str(dataset/'native/native_0001.png'),native)
            cv2.imwrite(str(dataset/'sample_tile_0001.png'),np.zeros((32,32),np.uint8))
            (labels/'sample_tile_0001.txt').write_text('0 0.25 0.25 0.75 0.25 0.75 0.75 0.25 0.75\n')
            (dataset/'valid_masks').mkdir()
            cv2.imwrite(str(dataset/'valid_masks/v1.png'),np.full(native.shape,255,np.uint8))
            rec=dict(id=1,filename='sample_tile_0001.png',native_filename='native/native_0001.png',
                     valid_mask='valid_masks/v1.png',valid_pixels=native.size,transform=scale_metadata(64,64,32))
            (dataset/'overview/sample_tiles_coords.json').write_text(json.dumps(dict(schema_version=3,tiles=[rec])))
            TopologicalFeatureExtractor(str(dataset),str(labels),str(out),'sample',
                                        polygon_profile='pixel_edges').execute()
            rows=pd.read_csv(str(out/'sample_features.csv'))
            self.assertEqual(len(rows),1);self.assertEqual(rows.iloc[0]['Area'],576)
            self.assertEqual(rows.iloc[0]['Source_Pixels_Per_Output_Pixel'],2)
            self.assertEqual(rows.iloc[0]['Measurement_Space'],'source_pixels')

    def test_target_config_1500(self):
        slicer = SmartSlicer(target_size=config.TARGET_SIZE, margin_start=config.MARGIN_START,
                             margin_end=config.MARGIN_END, dynamic_step=config.DYNAMIC_EXPANSION_STEP,
                             min_margin_limit=config.MIN_MARGIN_LIMIT)
        self.assertEqual(slicer.target_size, 1500)
        self.assertLess(slicer.max_step, slicer.target_size)
        self.assertEqual((slicer.base_step, slicer.max_step, slicer.dynamic_step, slicer.min_margin_limit),
                         (1125, 1462, 22, 375))

if __name__=='__main__':unittest.main()
