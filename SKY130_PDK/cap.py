import math
import os
from align.primitive.default.canvas import DefaultCanvas
from align.schema.constraint import PlaceOnGrid, OffsetsScalings
from align.cell_fabric.generators import *
from align.cell_fabric.grid import *

import logging
logger = logging.getLogger(__name__)

class CapGenerator(DefaultCanvas):

    def __init__(self, pdk):
        super().__init__(pdk)
        self.metadata = {}
 
        self.m3n = self.addGen( Wire( 'm3n', 'CapMIMLayer', 'v',
                                     clg=UncoloredCenterLineGrid( pitch=self.pdk['M3']['Pitch'], width=self.pdk['M3']['Width']),
                                     spg=EnclosureGrid(pitch=self.pdk['M2']['Pitch'], stoppoint=self.pdk['V2']['VencA_H'] + self.pdk['M2']['Width']//2, check=False)))
        
        self.m5_offset = self.pdk['CapMIMLayer']['Enclosure'] + self.pdk['CapMIMContact']['Enclosure'] + self.pdk['CapMIMContact']['WidthX']//2
        self.m5n = self.addGen(Wire( 'm5n', 'M5', 'v',
                                     clg=UncoloredCenterLineGrid( pitch=2*self.pdk['Cap']['m5Width'], width=self.pdk['Cap']['m5Width'], offset=self.m5_offset),
                                     spg=EnclosureGrid(pitch=self.pdk['M4']['Pitch']//2, stoppoint=self.pdk['CapMIMContact']['Enclosure'], offset=0, check=False)))

        self.Cboundary = self.addGen( Region( 'Cboundary', 'Cboundary', h_grid=self.m2.clg, v_grid=self.m1.clg))


        clg_mim = UncoloredCenterLineGrid( pitch=2, width=2)

        self.CapMIMC = self.addGen( Region( 'CapMIMC', 'CapMIMContact', h_grid=clg_mim, v_grid=clg_mim))

        self.v4_x = self.addGen( Via( 'v4_x', 'V4',
                                        h_clg=self.m4.clg, v_clg=self.m5n.clg,
                                        WidthX=self.v4.WidthX, WidthY=self.v4.WidthY,
                                        h_ext=self.v4.h_ext, v_ext=self.v4.v_ext))

    def addCap( self, length, width):
        x_length = int(length)
        y_length = int(width)

        strict = os.getenv("ALIGN_SKY130_STRICT", "").lower() in {"1", "true", "yes", "on"}

        m1_p = self.pdk['M1']['Pitch']
        m2_p = self.pdk['M2']['Pitch']
        m4_p = self.pdk['M4']['Pitch']
        m4_offset = self.pdk['M4'].get('Offset', 0)
        m4_grid_pitch = m4_p
        m4_grid_offset = m4_offset
        if strict:
            env_pitch = os.getenv("ALIGN_SKY130_STRICT_M4_PITCH")
            env_offset = os.getenv("ALIGN_SKY130_STRICT_M4_OFFSET")
            if env_pitch is not None:
                try:
                    m4_grid_pitch = int(env_pitch)
                except ValueError:
                    m4_grid_pitch = m4_p
            else:
                m4_grid_pitch = m4_p
            if env_offset is not None:
                try:
                    m4_grid_offset = int(env_offset)
                except ValueError:
                    m4_grid_offset = m4_offset
            else:
                m4_grid_offset = m4_offset

        m4n_xwidth = x_length + 2*self.pdk['CapMIMLayer']['Enclosure']
        m4n_ywidth = y_length + 2*self.pdk['CapMIMLayer']['Enclosure']
        
        m4n = Wire( 'm4n', 'M4', 'v',
                                     clg=UncoloredCenterLineGrid( pitch=2*m4n_xwidth, width=m4n_xwidth, offset=m4n_xwidth//2),
                                     spg=EnclosureGrid(pitch=y_length, stoppoint=self.pdk['CapMIMLayer']['Enclosure'], check=False))

        m4n_plate = Wire( 'm4n_plate', 'M4', 'v',
                                     clg=UncoloredCenterLineGrid( pitch=m4n_xwidth-self.pdk['Cap']['m4Width']//2, width=self.pdk['Cap']['m4Width'], offset=0),
                                     spg=EnclosureGrid(pitch=self.pdk['M4']['Pitch'], stoppoint=0, offset=-self.pdk['M4']['Width']//4, check=False))
        mimcap = Wire( 'mim', 'CapMIMLayer', 'v',
                                     clg=UncoloredCenterLineGrid( pitch=2*x_length, width=x_length, offset=x_length//2+self.pdk['CapMIMLayer']['Enclosure']),
                                     spg=EnclosureGrid(pitch=y_length, stoppoint=0, check=False))


        x_number = math.ceil(m4n_xwidth/m1_p)
        y_number_m4 = math.ceil((y_length+self.pdk['CapMIMLayer']['Enclosure']+0.5*self.pdk['M4']['Width'])/self.pdk['M4']['Pitch'])
        y_number = math.ceil((y_number_m4*self.pdk['M4']['Pitch'])/m2_p)

        logger.debug( f"Number of wires {x_number} {y_number}")

        self.addWire( mimcap, None, 0, (0, -1), (1, 1))
        gridx0= (self.m5_offset - self.pdk['CapMIMContact']['WidthX']//2)//2
        gridx1= gridx0 + self.pdk['CapMIMContact']['WidthX']//2
        self.addRegion( self.CapMIMC, None, gridx0, 150, gridx1, 250)

        minus_plate = m4n.segment(None, 0, (0, -1), (1, 1))
        minus_center = (minus_plate['rect'][1] + minus_plate['rect'][3]) // 2
        plus_plate = m4n_plate.segment(None, 1, (y_number_m4 - 1 - 1, -1), (y_number_m4, 1))
        plus_center = (plus_plate['rect'][1] + plus_plate['rect'][3]) // 2

        if strict:
            def snap_to_grid(center, pitch, offset):
                if pitch == 0:
                    return center
                return ((center - offset + pitch // 2) // pitch) * pitch + offset

            minus_snap = snap_to_grid(minus_center, m4_grid_pitch, m4_grid_offset)
            plus_snap = snap_to_grid(plus_center, m4_grid_pitch, m4_grid_offset)
            minus_delta = minus_snap - minus_center
            plus_delta = plus_snap - plus_center
            if minus_delta:
                # Keep CapMIM shapes aligned with the snapped M4 plate so enclosure checks pass in strict mode.
                for term in self.terminals:
                    if term["layer"] in ("CapMIMLayer", "CapMIMContact"):
                        term["rect"][1] += minus_delta
                        term["rect"][3] += minus_delta
            minus_plate['rect'][1] += minus_delta
            minus_plate['rect'][3] += minus_delta
            plus_plate['rect'][1] += plus_delta
            plus_plate['rect'][3] += plus_delta
            minus_center = minus_snap
            plus_center = plus_snap
            minus_plate['netName'] = 'MINUS'
            minus_plate['netType'] = 'pin'
            plus_plate['netName'] = 'PLUS'
            plus_plate['netType'] = 'pin'
            self.transform_and_add(minus_plate)
            self.transform_and_add(plus_plate)
        else:
            self.addWire( m4n, 'MINUS', 0, (0, -1), (1, 1), netType='pin')
            self.addWire( m4n_plate, 'PLUS', 1, (y_number_m4-1-1, -1), (y_number_m4, 1), netType='pin')

        m4_plate_clg = UncoloredCenterLineGrid(pitch=self.pdk['M4']['Pitch'],
                                               width=self.pdk['M4']['Width'],
                                               offset=minus_center)
        v4_pin_minus = Via(
            'v4_pin_minus', 'V4',
            h_clg=m4_plate_clg, v_clg=self.m5n.clg,
            WidthX=self.v4_x.WidthX, WidthY=self.v4_x.WidthY,
            h_ext=self.v4_x.h_ext, v_ext=self.v4_x.v_ext)

        self.addWireAndViaSet('MINUS', self.m5n, v4_pin_minus, 0, [0])
 
        self.addRegion( self.boundary, 'Boundary', -2, -6,
                        x_number+1,
                        y_number+3)

        self.metadata['constraints'] = [
            PlaceOnGrid(direction='H', pitch=m4_grid_pitch,
                        ored_terms=[OffsetsScalings(offsets=[m4_grid_offset], scalings=[1, -1])]).dict()
        ]

        #self.addRegion( self.Cboundary, 'Cboundary', None,
        #                    -1, -1,
        #                    last_x_track  + x * grid_cell_x_pitch + 1 + p,
        #                    last_y1_track + y * grid_cell_y_pitch + 1)

        logger.debug( f"Computed Boundary: {self.terminals[-1]} {self.terminals[-1]['rect'][2]} {self.terminals[-1]['rect'][2]%80}")
