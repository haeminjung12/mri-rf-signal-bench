"""Independent physical-coordinate and acquisition/reconstruction checks."""
import cmath
import math
import unittest

import imaging as im


def fixture(mode='projection',action='inspect',index=0):
    return dict(mode=mode,action=action,index=index,records=[],base=dict(te=10,tr=24,t2=50,lo=3200,gain=60,gx=0,referenceArea=548),
                mask=''.join('1' if (x-22)**2+(z-25)**2<14**2 and (x-17)**2+(z-19)**2>5**2
                             else '0' for z in range(48) for x in range(48)),
                coil=dict(turns=10,length=12,diam=15.875,awg=24,material='copper',loss='q',
                          q=60,target=3.3,mask1=21,mask2=2,trim1=41.9,trim2=35.6),
                spatial=dict(gx=0,gy=6,gz=0,dx=.8,dy=.8,dz=.8,
                             width=.5,drive=1,phase=0,offsetHz=0,bandwidth=500,readMs=2.,receiverBw=16.,readG=50*16/(im.GYRO*1e-6)))


def correlation(a,b):
    x=sum(a)/len(a);y=sum(b)/len(b)
    return sum((v-x)*(w-y) for v,w in zip(a,b))/math.sqrt(sum((v-x)**2 for v in a)*sum((w-y)**2 for w in b))


class ProjectionTests(unittest.TestCase):
    def test_class_excitation_integrates_full_depth_and_centers_encoding(self):
        for mode,step in [('projection',0),('phaseEncoding',3)]:
            req=fixture(mode,index=step)
            req['spatial']['excitation']='volume'
            d=im.experiment(req)
            self.assertEqual(d['excitation'],'volume')
            self.assertFalse(any(e[0]=='Gy' for e in d['events']))
            self.assertAlmostEqual(sum(d['section'])*(48/im.N)**2,req['mask'].count('1'))
            self.assertTrue(all(e[2]<6 for e in d['events'] if e[0] in ('Gx','Gz') and e[1]<d['start']))
            frame=d['spin']['frames'][d['spin']['times'].index(11.)]
            self.assertAlmostEqual(frame[6],0.)
            self.assertAlmostEqual(frame[4],0 if mode=='projection' else im.K[step+im.N//2])
            req['spatial']['excitation']='slice'
            slab=im.experiment(req)
            self.assertEqual(d['whiteLevel'],slab['whiteLevel'])
            ratio=slab['thickness']/im.BENCH_DEPTH_MM
            self.assertAlmostEqual(sum(slab['section'])/sum(d['section']),ratio)
            for full,thin in zip(d['echo'],slab['echo']):
                self.assertLess(abs(complex(*thin)-complex(*full)*ratio),1e-8)

    def test_oblique_plane_and_rf_encoding(self):
        p=fixture()
        p['spatial'].update(gx=3,gy=4,gz=0,offsetHz=425.77)
        d=im.experiment(p)
        self.assertEqual(d['normal'],(.6,.8,0.))
        self.assertAlmostEqual(d['offset'],2.)
        self.assertAlmostEqual(d['thickness'],500/(42.577*5))
        e=im.experiment(dict(p,index=90))
        self.assertEqual(d['section'],e['section'])
        self.assertAlmostEqual(im.dot(d['readDir'],e['readDir']),0)
        self.assertAlmostEqual(im.dot(d['normal'],e['readDir']),0)
        p['spatial']['dx']=.6
        changed=im.experiment(p)
        for lane in ('RF','Gy','Gz','ADC'):
            self.assertEqual([v for v in d['events'] if v[0]==lane],[v for v in changed['events'] if v[0]==lane])
        p['spatial']['drive']=0
        self.assertTrue(all(abs(complex(*z))<1e-15 for z in im.experiment(p)['echo']))

    def test_component_spokes_recall_with_independent_strengths(self):
        req=fixture(action='acquire')
        req['readVector']=[6,0,8]
        first=im.experiment(req)
        self.assertAlmostEqual(first['index'],math.degrees(math.atan2(6,8)))
        self.assertEqual(first['readG'],10)
        second=im.experiment(dict(req,readVector=[-16,0,12],records=first['records'],
                                  readStrengths=first['readStrengths']))
        self.assertEqual(first['section'],second['section'])
        self.assertEqual(len(second['records']),2)
        self.assertAlmostEqual(second['index'],360-math.degrees(math.atan2(16,12)))
        self.assertEqual(dict(second['readStrengths'])[second['index']],20)
        recalled=im.experiment(dict(req,action='inspect',records=second['records'],
                                    readStrengths=second['readStrengths']))
        self.assertEqual(first['echo'],recalled['echo'])
        self.assertEqual(second['recon'],recalled['recon'])
        for invalid in ([6,1,8],[40,0,40]):
            with self.assertRaises(ValueError):
                im.experiment(dict(req,readVector=invalid))

    def test_zero_readout_saves_and_recalls_reference_without_a_spoke(self):
        req=fixture(action='acquire')
        req['spatial']['excitation']='volume'
        zero=im.experiment(dict(req,readVector=[0,0,0]))
        self.assertTrue(zero['reference'])
        self.assertIsNone(zero['readFov'])
        self.assertIsNone(zero['readPixel'])
        self.assertEqual((zero['k'],zero['profiles'],zero['projection']), ((),[],[]))
        self.assertGreater(max(abs(complex(*z)) for z in zero['echo']),1.)
        self.assertTrue(all(max(map(abs,frame[4:7]))==0 for frame in zero['spin']['frames']))
        self.assertEqual(max(zero['recon']),0.)
        self.assertEqual(zero['records'],[[-1,zero['echo']]])
        one=im.experiment(dict(req,index=0,records=zero['records'],readStrengths=zero['readStrengths']))
        self.assertEqual([key for key,_ in one['profiles']],[0])
        self.assertGreater(max(one['recon']),0.)
        recall=im.experiment(dict(req,index=0,readVector=[0,0,0],action='inspect',
                                  records=one['records'],readStrengths=one['readStrengths']))
        self.assertTrue(recall['recorded'])
        self.assertEqual(recall['echo'],zero['echo'])
        self.assertEqual(recall['recon'],one['recon'])

    def test_magnitude_sinogram_reconstructs_opposite_echo_phases_and_directions(self):
        req=fixture()
        # One detector bin at +3.4375 mm, and its reversal on an opposed readout.
        feature=[float(i==21) for i in range(im.N)]
        forward=im.forward(feature)
        backward=im.forward(feature[::-1])
        one=im.experiment(dict(req,records=[[0,im.pairs(forward)]]))
        opposed=im.experiment(dict(req,records=[[0,im.pairs(forward)],
                                                [180,im.pairs([-v for v in backward])]]))
        self.assertEqual([angle for angle,_ in opposed['profiles']],[0])
        self.assertAlmostEqual(max(opposed['profiles'][0][1]),1.)
        self.assertEqual(opposed['profiles'][0][1].index(max(opposed['profiles'][0][1])),21)
        self.assertLess(max(abs(x-y) for x,y in zip(one['recon'],opposed['recon'])),1e-12)
        self.assertGreater(max(opposed['recon']),.2)
        self.assertEqual(opposed['recon'],im.backproject(opposed['profiles']))

    def test_continuous_oblique_direction(self):
        req=fixture()
        req['spatial']['gz']=12.3
        first=im.experiment(req)
        req['spatial']['gz']=12.4
        second=im.experiment(dict(req,sliceFrame=[first['normal'],first['u']]))
        tilt=math.acos(im.dot(first['normal'],second['normal']))
        self.assertLess(tilt,math.radians(.19))
        self.assertAlmostEqual(tilt,math.acos(im.dot(first['readDir'],second['readDir'])))
        self.assertAlmostEqual(im.dot(second['normal'],second['readDir']),0.)

    def test_point_projections_and_centered_transform(self):
        image=[0.]*(im.N**2);a,b=10,19;image[a*im.N+b]=1.
        for angle,index in ((0,b),(90,a),(180,im.N-1-b)):
            bins=im.projection_bins(image,angle)
            self.assertAlmostEqual(bins[index],1.)
            echo=im.forward(bins)
            for k,z in zip(im.K,echo):
                self.assertAlmostEqual(abs(z-cmath.exp(2j*math.pi*k*im.CENTERS[index]/1000)),0)
            inv=im.inverse(echo)
            self.assertLess(max(abs(x-y) for x,y in zip(inv,bins)),1e-12)

    def test_fixed_slice_reconstruction_from_records(self):
        p=fixture(action='series')
        d=im.experiment(p)
        self.assertEqual(len(d['records']),36)
        self.assertGreater(correlation(d['section'],d['recon']),.93)
        replay=im.experiment(dict(p,action='inspect',index=90,records=d['records']))
        self.assertEqual(d['recon'],replay['recon'])
        for row in replay['records']:
            if row[0]==90:self.assertEqual(replay['echo'],row[1])
        self.assertEqual(max(im.experiment(fixture())['recon']),0.)


class PhaseEncodingTests(unittest.TestCase):
    def test_signed_phase_moment_and_displaced_point(self):
        a,b=7,23
        point=[0.]*(im.N**2)
        point[a*im.N+b]=1.
        for step in (-16,-3,0,5,15):
            data=im.experiment(fixture('phaseEncoding',index=step))
            self.assertAlmostEqual(data['kPhase'],step/.020)
            x_area=sum((end-start)*g for lane,start,end,g in data['events'] if lane=='Gx')
            self.assertAlmostEqual(x_area*im.GYRO*1e-6,step/.020)
            self.assertEqual(data['readDir'],(0,0,1))
            for kz,z in zip(im.K,im.cartesian_line(point,step)):
                phase=2*math.pi*(step/.020*im.CENTERS[a]+kz*im.CENTERS[b])/1000
                self.assertLess(abs(z-cmath.exp(1j*phase)),1e-12)

    def test_full_inverse_and_line_recall(self):
        req=fixture('phaseEncoding','series')
        data=im.experiment(req)
        self.assertEqual([i for i,_ in data['records']],list(range(-16,16)))
        # Finite voxel aperture and spin evolution during readout affect the
        # acquired image. Test exact transform inversion using ideal line inputs.
        ideal={i:im.cartesian_line(data['section'],i) for i in range(-16,16)}
        inverse=im.cartesian_reconstruction(ideal,im.K,im.CENTERS)
        self.assertLess(max(abs(a-b) for a,b in zip(inverse,data['section'])),1e-12)
        self.assertGreater(correlation(data['section'],data['recon']),.95)
        rows=dict(data['records'])
        partial=im.experiment(dict(req,action='acquire',index=3,records=[[3,rows[3]]]))
        self.assertEqual(partial['records'],[[3,rows[3]]])
        self.assertEqual(partial['echo'],rows[3])
        self.assertNotEqual(data['recon'],partial['recon'])
        zero_line=[[0.,0.]]*im.N
        replay=im.experiment(dict(req,action='inspect',index=0,records=[[0,zero_line]]))
        self.assertEqual(replay['records'],[[0,zero_line]])
        self.assertEqual(max(replay['recon']),0)
        self.assertEqual(replay['echo'],zero_line)
        for invalid in (-17,16):
            with self.assertRaises(ValueError):
                im.experiment(dict(req,index=invalid))

    def test_oblique_encoding_axes_and_rf_phase(self):
        req=fixture('phaseEncoding','inspect',-7)
        req['spatial'].update(gx=-2,gy=4,gz=3)
        d=im.experiment(req)
        self.assertAlmostEqual(im.dot(d['u'],d['normal']),0.)
        self.assertAlmostEqual(im.dot(d['u'],d['readDir']),0.)
        for i,axis in enumerate('xyz'):
            total=sum(g*(end-start) for lane,start,end,g in d['events']
                      if lane=='G'+axis and start==d['phaseStart'])
            read_pre=(-d['readDir'][i]*d['readG']*d['readMs']/2 if abs(d['phaseStart']-(d['start']-.6))<1e-9 else 0.)
            self.assertAlmostEqual(total-read_pre,d['u'][i]*d['phaseArea'])
        req['spatial']['phase']=90
        rotated=im.experiment(req)
        # The physical transverse response rotates by exactly −90°. A finite
        # real-IF record has small leakage from the negative-frequency image.
        peak=max(abs(complex(*v)) for v in d['echo'])
        for before,after in zip(d['echo'],rotated['echo']):
            self.assertLess(abs(complex(*before)*(-1j)-complex(*after)),.002*peak)


class HardwareAcquisitionTests(unittest.TestCase):
    def test_receiver_dc_matches_hardware_for_same_mask_and_coil(self):
        import viewer
        req=fixture('phaseEncoding')
        # A quarter-cycle IF phase at TE gives a substantial real voltage
        # for the nominal y-directed spin echo.
        req['base']['lo']=3200.025
        mask,base,coil=req['mask'],req['base'],req['coil']
        columns=[mask[i::48].count('1') for i in range(48)]
        hardware=viewer.experiment(dict(params=base,coil=coil,columns=columns,
                                        referenceArea=base['referenceArea'],repetitions=1))
        echo=next(row for row in hardware['frames'] if abs(row[0]-11)<1e-9)
        for mode in ('phaseEncoding','projection'):
            acquisition=im.experiment(dict(req,mode=mode))
            rx=acquisition['receiverAcquisition']
            idx=round((11.-rx['startMs'])*rx['sampleRateHz']/1000)
            expected=complex(*echo[14:16])*1e6*acquisition['thickness']/im.BENCH_DEPTH_MM
            carrier=cmath.rect(1,math.tau*rx['ifHz']*.010)
            self.assertGreater(abs((expected*carrier).real),100.)
            self.assertAlmostEqual(rx['rawUv'][idx],(expected*carrier).real,delta=1e-7)

    def test_air_single_pixel_and_receiver_changes(self):
        req=fixture('phaseEncoding','series')
        empty='0'*(48*48)
        air=im.experiment(dict(req,mask=empty))
        self.assertEqual(max(air['recon']),0.)
        # Pixel at the upper right in the hardware mask. Integrated water area is conserved.
        x,row=43,6
        pos=row*48+x
        req['mask']=empty[:pos]+'1'+empty[pos+1:]
        single=im.experiment(req)
        self.assertAlmostEqual(sum(single['section'])*48**2/im.N**2,
                               single['thickness']/im.BENCH_DEPTH_MM)
        occupied=[divmod(i,im.N) for i,s in enumerate(single['section']) if s]
        self.assertTrue(occupied and all(a>im.N//2 and b>im.N//2 for a,b in occupied))
        peak=max(single['recon'])
        req['base']['gain']-=20
        lower=im.experiment(req)
        self.assertAlmostEqual(max(lower['recon'])/peak,.1)
        self.assertEqual(lower['whiteLevel'],single['whiteLevel'])
        req['coil']['mask1']=0
        detuned=im.experiment(req)
        self.assertEqual(detuned['section'],single['section'])
        self.assertLess(max(detuned['recon']),max(lower['recon'])/1000)


class ReceiverSamplingTests(unittest.TestCase):
    def test_if_bandwidth_rejects_outside_feature_and_preserves_readout_grid(self):
        req=fixture('phaseEncoding','series')
        # The water feature near +7.2 mm is outside a 10 mm receiver FOV.
        req['mask']=''.join('1' if x in range(20,27) and j in range(5,9) else '0'
                            for j in range(48) for x in range(48))
        full=im.experiment(req)
        req['spatial']['receiverBw']=8
        narrow=im.experiment(req)
        req['spatial']['readMs']=1
        short=im.experiment(req)
        for result,fov,count,pixel in [(full,20,32,.625),(narrow,10,16,.625),(short,10,8,1.25)]:
            self.assertAlmostEqual(result['readG'],full['readG'])
            self.assertAlmostEqual(result['readFov'],fov)
            self.assertAlmostEqual(result['readPixel'],pixel)
            self.assertEqual(result['readCount'],count)
            self.assertEqual(len(result['echo']),count)
            self.assertEqual(len(result['recon']),im.N*count)
        def center_z(d):
            n=d['readCount']
            energy=[sum(val**2 for val in d['recon'][i::n]) for i in range(n)]
            return sum((((i+.5)/n-.5)*d['readFov'])*v for i,v in enumerate(energy))/sum(energy)
        self.assertAlmostEqual(center_z(full),7.2,delta=full['readPixel'])
        # The acquisition FFT rejects the out-of-band peak ahead of decimation.
        # A finite rectangular acquisition still has leakage near the band edges.
        self.assertLess(max(narrow['recon']),.04*max(full['recon']))
        self.assertAlmostEqual(abs(short['k'][0]),abs(narrow['k'][0])/2)

class LinkedViewTests(unittest.TestCase):
    def test_imperfect_refocuser_rotates_spatial_phase_before_readout(self):
        from array import array
        from base64 import b64decode
        import sys
        import stage1
        req=fixture()
        req['spatial']['excitation']='volume'
        req['coil']['turns']=11
        result=im.experiment(req)
        spin=result['spin']
        site=next(j for j,pos in enumerate(spin['positions']) if pos[2]==4.6875)
        i=spin['times'].index(6.25)
        k=i*len(spin['sites'])+site
        def unpack(name):
            values=array('f');values.frombytes(b64decode(spin[name]))
            if sys.byteorder!='little':values.byteswap()
            return values
        xy=complex(*unpack('vectors')[2*k:2*k+2])/spin['weights'][site]
        z=unpack('zVectors')[k]/spin['weights'][site]
        pulses,fields,_=im.signal_path(req['spatial'],req['base'],req['coil'])
        # Direct Bloch evolution across one finite cell and a dense offset
        # distribution; the encoding gradient has ended before refocusing.
        pre=sum((b-a)*amp for lane,a,b,amp in result['events'] if lane=='Gz' and b<6.)
        packets=[(f,math.exp(-.5*(f/120)**2)) for f in range(-600,601,3)]
        moments=[]
        for sub in range(64):
            pos=(4.6875+((sub+.5)/64-.5)*im.DX)/1000
            phase=math.tau*im.GYRO*1e-6*pre*pos
            ts=[0.,.005,.00525]
            state=list(stage1.spin_states(ts,pulses,[fields.get(t,0j) for t in ts],packets,.05,1.,(),
                                          lambda t:phase if t>=.005 else 0.))[-1]
            moments.append(state)
        self.assertLess(abs(xy-sum(v['mxy'] for v in moments)/64),5e-5)
        self.assertAlmostEqual(z,sum(v['mz'] for v in moments)/64,delta=5e-5)

    def test_longitudinal_direction_survives_a_silent_echo(self):
        req=fixture('phaseEncoding')
        req['spatial'].update(excitation='volume',drive=0.)
        req['base']['t1']=500.
        spin=im.experiment(req)['spin']
        states={row[0]:row for row in spin['frames']}
        for t,mz in [(1.,1.),(6.,-1.),(11.,1-2*math.exp(-5/500))]:
            self.assertAlmostEqual(states[t][9],mz)
            self.assertLess(math.hypot(*states[t][7:9]),1e-12)

    def test_rendered_vectors_drive_real_if_and_extracted_bins_form_record(self):
        from array import array
        from base64 import b64decode
        import sys
        for mode,setting,index in [('phaseEncoding','nominal',-4),('phaseEncoding','detuned oblique',-4),
                                   ('projection','detuned oblique',36.86989765)]:
            req=fixture(mode,'acquire',index)
            if setting!='nominal':
                req['spatial'].update(gx=2,gz=-3,offsetHz=220,phase=47)
                req['base'].update(gx=-.75,te=12,t2=35,gain=37)
                req['coil']['mask1']=0
            d=im.experiment(req)
            spin=d['spin']
            local=array('f')
            local.frombytes(b64decode(spin['vectors']))
            if sys.byteorder!='little': local.byteswap()
            count=len(spin['sites'])
            receiver=complex(*spin['receiver'])
            # Independent DFT of the returned real ADC samples, followed by an
            # inverse DFT of the selected IF bins. A bypass around this path
            # would disagree when the finite record has spectral leakage.
            rx=d['receiverAcquisition']
            raw=rx['rawUv']
            n=d['readCount']
            origin=(rx['startMs']-rx['phaseOriginMs'])/1000
            band={}
            for q in range(-(n//2),n-n//2):
                frequency=rx['ifHz']+q*rx['binHz']
                coef=sum(v*cmath.exp(-1j*math.tau*frequency*i/rx['sampleRateHz']) for i,v in enumerate(raw))
                band[q]=coef*2/len(raw)*cmath.exp(-1j*math.tau*rx['ifHz']*origin)
            for j,value in enumerate(d['records'][0][1]):
                recovered=sum(v*cmath.exp(1j*math.tau*q*j/n) for q,v in band.items())
                self.assertLess(abs(recovered-complex(*value)),1e-8)
            for j,t in enumerate(spin['adcTimes']):
                i=spin['times'].index(t)
                x=local[2*count*i:2*count*(i+1):2]
                y=local[2*count*i+1:2*count*(i+1):2]
                contribution=complex(sum(x),sum(y))
                self.assertAlmostEqual(abs(contribution-complex(*spin['frames'][i][7:9])),0,delta=3e-8)
                sample=(t-rx['startMs'])*rx['sampleRateHz']/1000
                if abs(sample-round(sample))<1e-7:
                    phase=cmath.rect(1,math.tau*rx['ifHz']*(t-rx['phaseOriginMs'])/1000)
                    self.assertAlmostEqual(rx['rawUv'][round(sample)],(receiver*contribution*phase).real,
                                           delta=3e-8*abs(receiver))
                self.assertEqual(d['echo'][j],d['echoCurve'][j*((len(d['echoCurve'])-1)//d['readCount'])])
