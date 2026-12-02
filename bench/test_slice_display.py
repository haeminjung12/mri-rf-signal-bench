"""Slice selection in representative water spins and the pulse sequence."""
import math
import unittest

import imaging as im
from test_imaging import fixture


class SliceDisplayTests(unittest.TestCase):
    def test_thin_water_feature_and_narrow_off_grid_slice(self):
        # A single occupied source pixel, far from the old display grid.
        mask='0'*(48*23+21)+'1'+'0'*(48*48-48*23-22)
        normal,u,v=(0,1,0),(1,0,0),(0,0,1)
        fixed={tuple(pos) for pos in im.display_water(mask)}
        self.assertEqual(len(fixed),5)
        for center in (.5,1.5):
            section,cloud=im.sample_volume(mask,normal,u,v,center,.15)
            self.assertGreater(sum(section),0)
            self.assertTrue(fixed.issubset({tuple(pos) for pos in cloud}))
            self.assertTrue(any(abs(y-center)<=.075 for x,y,z in cloud))
            for x,y,z in cloud:
                pixel=math.floor((.5-z/im.FOV)*48)*48+math.floor((.5+x/im.FOV)*48)
                self.assertEqual(mask[pixel],'1')
                self.assertLessEqual(abs(y),im.BENCH_DEPTH_MM/2)

    def test_oblique_refocuser_selects_the_excited_slab(self):
        request=fixture()
        request['spatial'].update(excitation='slice',gx=3,gy=4,gz=0,offsetHz=425.77)
        result=im.experiment(request)
        ref=result['spin']['sliceMap']['ref']
        for center in (1.,ref):
            g,_=im.gradient_frame(result['events'],center,ref)
            self.assertEqual(g,[3,4,0])
        _,k=im.gradient_frame(result['events'],ref+.25,ref)
        self.assertAlmostEqual(im.dot(k,result['normal']),0.)
        offsets=[abs(im.dot(pos,result['normal'])-result['offset']) for pos in result['cloud']]
        self.assertLess(min(offsets),result['thickness']/2)
        self.assertGreater(max(offsets),result['thickness']/2)
        self.assertEqual(len(result['spin']['sliceMap']['components']),len(result['spin']['times']))
