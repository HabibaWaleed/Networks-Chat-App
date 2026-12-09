import socket
import qrcode
import qrcode.image.svg


def get_lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)    
    try:
        s.connect(("8.8.8.8", 80))    
        return s.getsockname()[0]     
    except OSError:                    
        return "127.0.0.1"
    finally:
        s.close()

def chat_url(port=8000):
    return f"http://{get_lan_ip()}:{port}/"


def show_qr(port=8000):
    url = chat_url(port)
    code = qrcode.QRCode(border=1)
    code.add_data(url)
    code.print_ascii(invert=True)  
    print("Scan to open the chat:", url)

def qr_svg(port=8000):
    img = qrcode.make(chat_url(port), image_factory=qrcode.image.svg.SvgPathImage)
    return img.to_string(encoding="unicode")

if __name__ == "__main__":
    show_qr()