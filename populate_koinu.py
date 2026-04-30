import pandas as pd
import json
import glob
import os

# Configuration Paths
BASE_EXCEL_PATH = 'sources/KOINU.xlsx'
JSON_DIR_PATTERN = 'koinu/*.json'
OUTPUT_EXCEL_PATH = 'sources/KOINU_FINAL.xlsx'

BASE_IDENTIFIER_COLUMNS = ['Item No.', 'Mfr Catalog No.', 'Item Description']
SHEET_FIELD_GROUPS = {
    'Images': ['url', 'source_url', 'product_url', 'product_id', 'title', 'image_urls', 'images'],
    'Overview': ['overview', 'description', 'categories', 'scraped_at'],
    'Specs': ['price', 'currency', 'specs'],
}


def normalize_value(value):
    """Convert JSON values into Excel-friendly strings."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ''

    if isinstance(value, list):
        if not value:
            return ''
        if all(not isinstance(item, (dict, list)) for item in value):
            return ' | '.join(str(item) for item in value)
        return json.dumps(value, ensure_ascii=False)

    if isinstance(value, dict):
        if not value:
            return ''
        return json.dumps(value, ensure_ascii=False)

    return str(value)

def load_json_data(pattern):
    """Loads and combines all JSON files from the given directory pattern."""
    all_products = []
    json_files = glob.glob(pattern)
    
    for file_path in json_files:
        with open(file_path, 'r', encoding='utf-8') as f:
            try:
                data = json.load(f)
                if isinstance(data, list):
                    all_products.extend(data)
                elif isinstance(data, dict):
                    all_products.append(data)
            except json.JSONDecodeError as e:
                print(f"Error reading {file_path}: {e}")
                
    return all_products


def collect_json_fields(json_data):
    """Collect every top-level field that appears in the JSON payloads."""
    fields = set()

    for product in json_data:
        if isinstance(product, dict):
            fields.update(product.keys())

    preferred_order = [
        'url',
        'source_url',
        'product_url',
        'product_id',
        'title',
        'price',
        'currency',
        'image_urls',
        'images',
        'overview',
        'description',
        'specs',
        'categories',
        'scraped_at',
    ]

    ordered_fields = [field for field in preferred_order if field in fields]
    ordered_fields.extend(sorted(fields - set(ordered_fields)))
    return ordered_fields

def find_matching_product(mfr_no, json_data):
    """
    Finds a matching product in the JSON data based on the Mfr Catalog No.
    It checks URLs, product IDs, and titles for a match.
    """
    if pd.isna(mfr_no) or not str(mfr_no).strip():
        return None
        
    mfr_no_lower = str(mfr_no).lower().strip()
    
    for product in json_data:
        # Create a combined string of common identifier fields to search within
        search_string = " ".join([
            str(product.get('url', '')),
            str(product.get('product_url', '')),
            str(product.get('product_id', '')),
            str(product.get('title', ''))
        ]).lower()
        
        if mfr_no_lower in search_string:
            return product
            
    return None


def get_field_value(product, field_name):
    """Return the best available value for a JSON field."""
    if field_name == 'images':
        return product.get('images', product.get('image_urls', ''))
    if field_name == 'overview':
        return product.get('overview', product.get('description', ''))
    return product.get(field_name, '')


def build_populated_row(base_identifiers, match, json_fields):
    """Build one Excel row containing the full matched JSON record."""
    row = dict(base_identifiers)

    for field_name in json_fields:
        row[field_name] = normalize_value(get_field_value(match, field_name)) if match else ''

    return row


def build_grouped_frame(full_frame, group_fields):
    """Select only the fields that belong to one grouped output sheet."""
    ordered_columns = list(BASE_IDENTIFIER_COLUMNS)

    for column in group_fields:
        if column in full_frame.columns and column not in ordered_columns:
            ordered_columns.append(column)

    return full_frame.reindex(columns=ordered_columns)

def main():
    if not os.path.exists(BASE_EXCEL_PATH):
        print(f"Error: Base file '{BASE_EXCEL_PATH}' not found.")
        return

    print("Loading base Excel file...")
    # Read the base excel sheet (assuming the target data is on the first sheet)
    base_df = pd.read_excel(BASE_EXCEL_PATH, sheet_name=0)
    
    print("Loading JSON data...")
    json_data = load_json_data(JSON_DIR_PATTERN)
    
    print(f"Loaded {len(json_data)} products from JSON files.")
    
    json_fields = collect_json_fields(json_data)
    print(f"Discovered {len(json_fields)} JSON fields: {', '.join(json_fields)}")

    # Store full rows once, then write the same data into the three grouped sheets.
    populated_rows = []
    
    print("Matching products...")
    for _, row in base_df.iterrows():
        # Using Mfr Catalog No. as the matching key
        mfr_no = row.get('Mfr Catalog No.') 
        item_no = row.get('Item No.')
        
        match = find_matching_product(mfr_no, json_data)
        
        # Base identifier dictionary to keep track of the product in new sheets
        base_identifiers = {
            'Item No.': item_no,
            'Mfr Catalog No.': mfr_no,
            'Item Description': row.get('Item Description')
        }

        populated_rows.append(build_populated_row(base_identifiers, match, json_fields))

    full_frame = pd.DataFrame(populated_rows)
    sheet_frames = {
        sheet_name: build_grouped_frame(full_frame, group_fields)
        for sheet_name, group_fields in SHEET_FIELD_GROUPS.items()
    }
    
    print("Saving to new Excel file...")
    # Write everything to a new Excel file to prevent accidental overwrites
    with pd.ExcelWriter(OUTPUT_EXCEL_PATH, engine='openpyxl') as writer:
        base_df.to_excel(writer, sheet_name='Base_Data', index=False)
        for sheet_name, frame in sheet_frames.items():
            frame.to_excel(writer, sheet_name=sheet_name[:31], index=False)
        
    print(f"Success! Populated data saved to '{OUTPUT_EXCEL_PATH}'.")

if __name__ == "__main__":
    main()