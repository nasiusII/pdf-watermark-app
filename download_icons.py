import os
import requests
import cairosvg

ICONS = [
    # White icons
    ('folder', 'white'),
    ('image', 'white'),
    ('droplet', 'white'),
    ('play', 'white'),
    ('file-text', 'white'),
    ('info', 'white'),
    ('sun', 'white'),
    ('help-circle', 'white'),
    ('settings', 'white'),
    # Dark icons (for light theme)
    ('folder', 'dark'),
    ('image', 'dark'),
    ('droplet', 'dark'),
    ('play', 'dark'),
    ('file-text', 'dark'),
    ('info', 'dark'),
    ('sun', 'dark'),
    ('help-circle', 'dark'),
    ('settings', 'dark'),
    # Red icons
    ('zap', 'red'),
    ('layout', 'red'),
    ('check-circle', 'red'),
    ('layers', 'red'),
]

COLORS = {
    'white': '#FFFFFF',
    'dark': '#1C1E21',
    'red': '#AF2324'
}

os.makedirs('icons', exist_ok=True)

for name, color_name in ICONS:
    url = f'https://raw.githubusercontent.com/feathericons/feather/master/icons/{name}.svg'
    res = requests.get(url)
    if res.status_code == 200:
        svg_content = res.text
        svg_content = svg_content.replace('stroke="currentColor"', f'stroke="{COLORS[color_name]}"')
        
        png_path = f'icons/{name}_{color_name}.png'
        cairosvg.svg2png(bytestring=svg_content.encode('utf-8'), write_to=png_path, output_width=64, output_height=64)
        print(f"Downloaded and converted {name} ({color_name})")
    else:
        print(f"Failed to download {name}")
