from PIL import Image

# 多尺寸打包，Windows 资源管理器缩放都清晰
img = Image.open("icon.png")
img.save("icon.ico", sizes=[(16,16), (32,32), (48,48), (64,64), (128,128), (256,256)], format="ICO")
print("转换完成：icon.ico")
