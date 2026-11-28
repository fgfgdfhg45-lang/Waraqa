"""يرسم أيقونة البرنامج app.ico (للمطور فقط، يحتاج Pillow)."""
from PIL import Image, ImageDraw

S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([32, 32, S - 32, S - 32], radius=230, fill=(79, 91, 213, 255))
d.polygon([(300, 210), (600, 210), (750, 360), (750, 814), (300, 814)], fill=(255, 255, 255, 255))
d.polygon([(600, 210), (750, 360), (600, 360)], fill=(196, 201, 247, 255))
for y, x in ((480, 670), (580, 670), (680, 560)):
    d.rounded_rectangle([380, y, x, y + 44], radius=22, fill=(79, 91, 213, 255))
img.save("app.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
