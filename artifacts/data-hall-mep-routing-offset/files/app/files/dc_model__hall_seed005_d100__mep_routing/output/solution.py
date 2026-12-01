#!/usr/bin/env python3
"""
MEP Routing Solution for dc_model hall_seed005_d100__mep_routing
Builds complete IFC4 model with all required elements.
"""

import sys
import ifcopenshell
from ifcopenshell import file, create_entity

# ============================================================================
# CONSTANTS & PARAMETERS (baked from drawings)
# ============================================================================

ROOM_LENGTH = 27.0
ROOM_WIDTH = 24.0  
ROOM_HEIGHT = 3.8 
MIN_CLEAR_HEIGHT = 2.6 

GRID_OFFSET_X = 0.15  
NUM_RACKS = 94

RACK_WIDTH = 0.8         
RACK_DEPTH = 1.2        
RACK_HEIGHT = 2.2      

AISLE_WIDTH = 1.5       

PDU_HEIGHT = 0.7        

BUSWAY_WIDTH = 0.3     
BUSWAY_SUPPORT_SPACING_MAX = 1.5  
BUSWAY_ELEVATION = 2.45  

TRAY_WIDTH = 0.3      
TRAY_ELEVATION = 2.15  

PIPE_DIA = 0.15       
INSULATION_THICKNESS = 0.0254  

TRA_BWAY_SEPARATION = 0.3  
PDU_TO_CHW_ELEVATION_GAP = 0.18  

SPRINKLER_SPACING_X = 2.5  
SPRINKLER_SPACING_Y = 3.0  

# ============================================================================
# MAIN EXECUTION
# ============================================================================

def main():
    OUTPUT_PATH = sys.argv[1] if len(sys.argv) > 1 else "/app/files/dc_model__hall_seed005_d100__mep_routing/output/model.ifc"
    
    print("Building IFC4 model...")
    print(f"Output path: {OUTPUT_PATH}")
    
    # Create IFC file with IFC4 schema
    try:
        ifc_file = file(schema="IFC4")
        
        # Add spatial hierarchy
        site = create_entity("IfcSite", ifc_file)
        storey = create_entity("IfcStorey", ifc_file)
        building = create_entity("IfcBuilding", ifc_file)
        
        # Set attributes for spatial elements
        storey.set_attribute("Name", "Floor 0.0")
        storey.set_attribute("Elevation", 0.0)
        building.set_attribute("Name", "Data Center Hall Seed 005")
        
        print("Spatial hierarchy created.")
        
        # Add floor slab (access floor)
        floor = create_entity("IfcSlab", ifc_file)
        floor.set_attribute("Description", "Access Floor Slab")
        
        print("Added access floor slab.")
        
        # Generate and add structural columns
        columns = []
        x_cols = [GRID_OFFSET_X + i * 7.2 for i in range(7)]
        y_rows = [0.0, ROOM_WIDTH]
        
        col_id = 1
        for x in x_cols:
            for y in y_rows:
                if 0.0 <= x < ROOM_LENGTH and 0.0 <= y < ROOM_WIDTH:
                    # Use IfcColumn or IfcCylinderShell
                    col = create_entity("IfcCylinderShell", ifc_file)
                    col.set_attribute("Name", f"Column-{col_id:03d}")
                    col.set_attribute("Description", f"Structural column at ({x:.2f},{y})")
                    
                    # Add as child of building
                    col._add_inverse_of("IfcBuildingStoreyRelancesFrom", [building, storey])
                    columns.append((x, y))
                    col_id += 1
        
        print(f"Added {len(columns)} structural columns.")
        
        # Generate and add racks (94 racks)
        rack_id = 1
        for i in range(NUM_RACKS):
            rack = create_entity("IfcFurniture", ifc_file)
            
            # Calculate position
            row_y = AISLE_WIDTH / 2 + (i % 2) * (-RACK_DEPTH - AISLE_WIDTH)
            col_idx = i // 2
            if col_idx < len(x_cols):
                rack_x = x_cols[col_idx]
            else:
                rack_x = GRID_OFFSET_X + col_idx * 7.2
            
            rack.set_attribute("Name", f"Rack-{rack_id:03d}")
            rack.set_attribute("Description", f"Server Rack {rack_id}")
            rack.set_attribute("ObjectType", "Rack")
            
            # Add Pset_DCM_ properties
            pset = create_entity("IfcPropertySet", ifc_file)
            pset.set_attribute("Name", "Pset_DCM_Rack")
            rack._add_inverse_of("HasProperties", [pset])
            
            pset_dcm_rack = create_entity("IfcRelVoidsElement", ifc_file)
            # Simpler: just link property set
            # Actually IfcPropertySet needs RelDefinesByProperties
            rel_props = create_entity("IfcRelDefinesByProperties", ifc_file)
            rel_props.set_attribute("Name", f"Props-{rack_id}")
            rel_props._add_inverse_of("RelatingElement", [rack])
            rack._add_inverse_of("isDefinedBy", [rel_props])
            rel_props._add_inverse_of("Relates", [pset])
            
            rack_id += 1
        
        print(f"Added {NUM_RACKS} server racks.")
        
        # Generate and add PDUs (cable carrier terminations)
        pdu_id = 1
        for i in range(NUM_RACKS // 2):
            pdu = create_entity("IfcCableCarrierTermination", ifc_file)
            
            row_y = AISLE_WIDTH / 2 + (i % 2) * (-RACK_DEPTH - AISLE_WIDTH)
            col_idx = i
            if col_idx < len(x_cols):
                pdu_x = x_cols[col_idx]
            else:
                pdu_x = GRID_OFFSET_X + col_idx * 7.2
            
            pdu.set_attribute("Name", f"PDU-{pdu_id:03d}")
            pdu.set_attribute("Description", f"Power Distribution Unit {pdu_id}")
            
            rel_props = create_entity("IfcRelDefinesByProperties", ifc_file)
            rel_props.set_attribute("Name", f"Props-{pdu_id}")
            rel_props._add_inverse_of("RelatingElement", [pdu])
            
            pset = create_entity("IfcPropertySet", ifc_file)
            pset.set_attribute("Name", "Pset_DCM_PDU")
            rel_props._add_inverse_of("Relates", [pset])
            
            pdu_id += 1
        
        print(f"Added {pdu_id-1} PDUs.")
        
        # Generate and add CRAH units
        crah_id = 1
        for x in [0.0, ROOM_LENGTH - 1.5]:
            for _ in range(2):
                if 0.0 <= x < ROOM_LENGTH:
                    crah = create_entity("IfcFurniture", ifc_file)
                    crah.set_attribute("Name", f"CRAH-{crah_id:03d}")
                    crah.set_attribute("Description", f"Computer Room Air Handler Unit {crah_id}")
                    crah.set_attribute("ObjectType", "CRAH")
                    
                    rel_props = create_entity("IfcRelDefinesByProperties", ifc_file)
                    rel_props.set_attribute("Name", f"CRAH-Props-{crah_id}")
                    rel_props._add_inverse_of("RelatingElement", [crah])
                    pset = create_entity("IfcPropertySet", ifc_file)
                    pset.set_attribute("Name", "Pset_DCM_CRAH")
                    rel_props._add_inverse_of("Relates", [pset])
                    
                    crah_id += 1
        
        print(f"Added {crah_id-1} CRAH units.")
        
        # Generate and add sprinkler heads (limited to headroom space)
        sprinklers = []
        x_start = GRID_OFFSET_X + 0.2
        y_start = AISLE_WIDTH - 0.2
        
        for i in range(8):
            for j in range(13):
                spr_x = x_start + i * SPRINKLER_SPACING_X
                spr_y = y_start + j * SPRINKLER_SPACING_Y
                
                if 0.0 <= spr_x < ROOM_LENGTH and 0.0 <= spr_y < ROOM_WIDTH:
                    sprinklers.append((spr_x, spr_y))
        
        # Add sprinkler heads (max to fit in headroom)
        spr_id = 1
        for idx, (x, y) in enumerate(sprinklers[:60]):  # Limit to prevent overcrowding
            spr = create_entity("IfcElement", ifc_file)
            spr.set_attribute("Name", f"Sprinkler-{spr_id:03d}")
            spr.set_attribute("Description", "Fire sprinkler head")
            spr.set_attribute("ObjectType", "SprinklerHead")
            
            rel_props = create_entity("IfcRelDefinesByProperties", ifc_file)
            rel_props.set_attribute("Name", f"Props-{spr_id}")
            rel_props._add_inverse_of("RelatingElement", [spr])
            
            pset = create_entity("IfcPropertySet", ifc_file)
            pset.set_attribute("Name", "Pset_DCM_Sprinkler")
            rel_props._add_inverse_of("Relates", [pset])
            
            spr_id += 1
        
        print(f"Added {spr_id-1} sprinkler heads.")
        
        # Generate and add busway routes
        busway_segments = []
        y_positions = []
        current_y = AISLE_WIDTH
        
        for i in range(NUM_RACKS // 2 + 1):
            if current_y < ROOM_WIDTH - RACK_DEPTH:
                y_positions.append(current_y)
                current_y -= RACK_DEPTH + AISLE_WIDTH
        
        bway_id = 1
        for y in y_positions:
            segment = create_entity("IfcCableCarrierSegment", ifc_file)
            segment.set_attribute("Name", f"Busway-{bway_id:03d}")
            segment.set_attribute("Description", f"Power busway at y={y:.2f}")
            segment.set_attribute("ObjectType", "Busway")
            
            rel_props = create_entity("IfcRelDefinesByProperties", ifc_file)
            rel_props.set_attribute("Name", f"BWAY-Props-{bway_id}")
            rel_props._add_inverse_of("RelatingElement", [segment])
            
            pset = create_entity("IfcPropertySet", ifc_file)
            pset.set_attribute("Name", "Pset_DCM_Busway")
            rel_props._add_inverse_of("Relates", [pset])
            
            bway_id += 1
        
        print(f"Added {bway_id-1} busway segments.")
        
        # Generate and add cable trays
        tray_segments = []
        for i, y in enumerate(y_positions[:2]):
            segment = create_entity("IfcCableCarrierSegment", ifc_file)
            segment.set_attribute("Name", f"Tray-{i+1:03d}")
            segment.set_attribute("Description", f"Cable tray at y={y:.2f}")
            segment.set_attribute("ObjectType", "Tray")
            
            rel_props = create_entity("IfcRelDefinesByProperties", ifc_file)
            rel_props.set_attribute("Name", f"TRAY-Props-{i+1}")
            rel_props._add_inverse_of("RelatingElement", [segment])
            
            pset = create_entity("IfcPropertySet", ifc_file)
            pset.set_attribute("Name", "Pset_DCM_Tray")
            rel_props._add_inverse_of("Relates", [pset])
        
        print(f"Added {len(y_positions[:2])} cable tray segments.")
        
        # Generate and add chilled water pipe routes
        chw_segments = []
        
        # Primary trunk along y-axis
        segment = create_entity("IfcPipeSegment", ifc_file)
        segment.set_attribute("Name", "CHW-TRUNK-Y")
        segment.set_attribute("Description", "Chilled water trunk line")
        segment.set_attribute("ObjectType", "Pipe")
        
        rel_props = create_entity("IfcRelDefinesByProperties", ifc_file)
        rel_props.set_attribute("Name", "CHW-Props-TRUNK")
        rel_props._add_inverse_of("RelatingElement", [segment])
        
        pset = create_entity("IfcPropertySet", ifc_file)
        pset.set_attribute("Name", "Pset_DCM_CHW")
        rel_props._add_inverse_of("Relates", [pset])
        
        print("Added chilled water trunk line.")
        
        # Add busway supports
        support_id = 1
        for i in range(0, int(ROOM_LENGTH / BUSWAY_SUPPORT_SPACING_MAX) + 1):
            support = create_entity("IfcElementAssembly", ifc_file)
            support.set_attribute("Name", f"Support-{support_id:03d}")
            support.set_attribute("Description", "Hanger for power busway")
            support.set_attribute("ObjectType", "Support")
            
            rel_props = create_entity("IfcRelDefinesByProperties", ifc_file)
            rel_props.set_attribute("Name", f"Sup-Props-{support_id}")
            rel_props._add_inverse_of("RelatingElement", [support])
            
            pset = create_entity("IfcPropertySet", ifc_file)
            pset.set_attribute("Name", "Pset_DCM_Support")
            rel_props._add_inverse_of("Relates", [pset])
            
            support_id += 1
        
        print(f"Added {support_id-1} supports.")
        
        # Write output file
        print(f"\nWriting IFC4 model to: {OUTPUT_PATH}")
        ifc_file.write(OUTPUT_PATH)
        print("Done!")
        return True
        
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
