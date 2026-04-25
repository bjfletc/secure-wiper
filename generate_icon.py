from PIL import Image, ImageDraw

def create_hdd_icon(filename='hdd_icon.png', size=(200, 200)):
    # Create transparent image
    img = Image.new('RGBA', size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Colors - using whites and grays so that multiplication colorizes it beautifully
    body_fill = (220, 220, 220, 255)
    body_outline = (180, 180, 180, 255)
    platter_fill = (245, 245, 245, 255)
    platter_outline = (200, 200, 200, 255)
    center_fill = (150, 150, 150, 255)
    arm_fill = (230, 230, 230, 255)
    arm_outline = (160, 160, 160, 255)

    # Chassis
    draw.rounded_rectangle([25, 15, 175, 185], radius=12, fill=body_fill, outline=body_outline, width=3)

    # Main Platter
    draw.ellipse([35, 25, 165, 155], fill=platter_fill, outline=platter_outline, width=3)
    
    # Platter decorative rings
    draw.ellipse([50, 40, 150, 140], outline=platter_outline, width=1)
    draw.ellipse([70, 60, 130, 120], outline=platter_outline, width=1)
    
    # Spindle center
    draw.ellipse([85, 75, 115, 105], fill=center_fill, outline=arm_outline, width=2)
    draw.ellipse([95, 85, 105, 95], fill=(100, 100, 100, 255))

    # Actuator Arm Base
    draw.ellipse([135, 135, 165, 165], fill=center_fill, outline=arm_outline, width=2)
    draw.ellipse([145, 145, 155, 155], fill=(100, 100, 100, 255))

    # Actuator Arm
    draw.polygon([(143, 143), (157, 147), (95, 75), (85, 85)], fill=arm_fill, outline=arm_outline)
    
    # Read/Write Head
    draw.polygon([(90, 80), (95, 85), (80, 70)], fill=(200, 200, 200, 255), outline=arm_outline)

    # Screws on chassis
    screws = [(35, 25), (155, 25), (35, 165), (155, 165)]
    for sx, sy in screws:
        draw.ellipse([sx, sy, sx+10, sy+10], fill=center_fill, outline=body_outline, width=1)

    img.save(filename)
    print(f"Saved {filename}")

if __name__ == '__main__':
    create_hdd_icon()
