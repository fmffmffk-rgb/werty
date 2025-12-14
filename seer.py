import socket
import threading
import os
import json
import hashlib
import time
from datetime import datetime
from pathlib import Path

class خادم_الدردشة_المتقدم:
    def __init__(self, host='127.0.0.1', port=5555):
        self.host = host
        self.port = port
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind((host, port))
        self.server.listen(10)
        
        # مجلد تخزين الملفات
        self.مجلد_الملفات = "ملفات_الخادم"
        if not os.path.exists(self.مجلد_الملفات):
            os.makedirs(self.مجلد_الملفات)
        
        # تخزين البيانات
        self.clients = {}  # {client_socket: username}
        self.usernames = {}  # {username: client_socket}
        self.messages = []
        self.file_transfers = {}  # تتبع عمليات نقل الملفات
        
        print("=" * 50)
        print(f"🟢 خادم الدردشة المتقدم يعمل على {host}:{port}")
        print(f"📁 مجلد الملفات: {os.path.abspath(self.مجلد_الملفات)}")
        print("=" * 50)
        
        # بدء خادم الملفات
        self.start_file_server()
    
    def start_file_server(self):
        """بدء خادم منفصل للملفات"""
        self.file_server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.file_server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.file_server.bind((self.host, self.port + 1))
        self.file_server.listen(5)
        
        file_thread = threading.Thread(target=self.accept_file_connections)
        file_thread.daemon = True
        file_thread.start()
        
        print(f"📤 خادم الملفات يعمل على المنفذ {self.port + 1}")
    
    def accept_file_connections(self):
        """قبول اتصالات نقل الملفات"""
        while True:
            try:
                client_socket, address = self.file_server.accept()
                thread = threading.Thread(target=self.handle_file_transfer, args=(client_socket,))
                thread.daemon = True
                thread.start()
            except:
                break
    
    def handle_file_transfer(self, client_socket):
        """معالجة نقل الملف"""
        try:
            # استقبال معلومات الملف
            file_info_data = client_socket.recv(1024).decode('utf-8')
            if not file_info_data:
                return
            
            file_info = json.loads(file_info_data)
            filename = file_info['filename']
            filesize = file_info['filesize']
            sender = file_info['sender']
            file_id = file_info.get('file_id', str(time.time()))
            
            print(f"📥 استقبال ملف: {filename} ({filesize} بايت) من {sender}")
            
            # مسار حفظ الملف
            safe_filename = self.make_filename_safe(filename)
            filepath = os.path.join(self.مجلد_الملفات, safe_filename)
            
            # استقبال الملف
            with open(filepath, 'wb') as file:
                received = 0
                while received < filesize:
                    data = client_socket.recv(4096)
                    if not data:
                        break
                    file.write(data)
                    received += len(data)
            
            # التحقق من حجم الملف
            actual_size = os.path.getsize(filepath)
            if actual_size == filesize:
                # حساب الهاش للملف
                file_hash = self.calculate_file_hash(filepath)
                
                # إعلام المرسل بنجاح الاستقبال
                response = {
                    'status': 'success',
                    'filepath': filepath,
                    'file_hash': file_hash,
                    'file_id': file_id
                }
                client_socket.send(json.dumps(response).encode('utf-8'))
                
                # إعلام جميع المستخدمين
                message = f"📎 {sender} أرسل ملف: {filename} ({self.format_size(filesize)})"
                self.broadcast_message(message, sender=sender)
                
                print(f"✅ تم استقبال الملف بنجاح: {filename}")
            else:
                raise Exception("حجم الملف غير متطابق")
                
        except Exception as e:
            print(f"❌ خطأ في نقل الملف: {e}")
            try:
                error_response = {'status': 'error', 'message': str(e)}
                client_socket.send(json.dumps(error_response).encode('utf-8'))
            except:
                pass
        finally:
            client_socket.close()
    
    def broadcast_message(self, message, sender=None):
        """بث رسالة لجميع العملاء"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        full_message = f"[{timestamp}] {message}"
        
        # حفظ في السجل
        self.messages.append(full_message)
        
        # إرسال للجميع
        for client in list(self.clients.keys()):
            try:
                client.send(full_message.encode('utf-8'))
            except:
                self.remove_client(client)
    
    def handle_client_command(self, client, username, command):
        """معالجة أوامر المستخدم"""
        if command == '/المستخدمون':
            users = "👥 المستخدمون المتصلون: " + ", ".join(self.usernames.keys())
            client.send(users.encode('utf-8'))
        
        elif command == '/الملفات':
            files = self.list_available_files()
            client.send(files.encode('utf-8'))
        
        elif command == '/مساعدة':
            help_text = """
📋 الأوامر المتاحة:
/المستخدمون - عرض المستخدمين المتصلين
/الملفات - عرض الملفات المتاحة
/الوقت - عرض الوقت الحالي
/مساعدة - عرض هذه القائمة
            """
            client.send(help_text.encode('utf-8'))
        
        elif command == '/الوقت':
            current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            time_msg = f"⏰ الوقت الحالي: {current_time}"
            client.send(time_msg.encode('utf-8'))
        
        elif command.startswith('/تحميل'):
            parts = command.split()
            if len(parts) > 1:
                filename = parts[1]
                self.send_file_info(client, filename)
            else:
                client.send("❌ الرجاء تحديد اسم الملف".encode('utf-8'))
        
        else:
            client.send("❌ أمر غير معروف. اكتب /مساعدة للقائمة".encode('utf-8'))
    
    def send_file_info(self, client, filename):
        """إرسال معلومات الملف للتحميل"""
        filepath = os.path.join(self.مجلد_الملفات, filename)
        if os.path.exists(filepath):
            filesize = os.path.getsize(filepath)
            file_info = {
                'filename': filename,
                'filesize': filesize,
                'available': True,
                'server_ip': self.host,
                'file_port': self.port + 1
            }
            client.send(json.dumps(file_info).encode('utf-8'))
        else:
            error_info = {
                'available': False,
                'message': f'الملف {filename} غير موجود'
            }
            client.send(json.dumps(error_info).encode('utf-8'))
    
    def list_available_files(self):
        """عرض قائمة الملفات المتاحة"""
        files = os.listdir(self.مجلد_الملفات)
        if not files:
            return "📁 لا توجد ملفات متاحة"
        
        files_list = "📁 الملفات المتاحة:\n"
        for i, filename in enumerate(files, 1):
            filepath = os.path.join(self.مجلد_الملفات, filename)
            size = os.path.getsize(filepath)
            files_list += f"{i}. {filename} ({self.format_size(size)})\n"
        
        return files_list
    
    def handle_client(self, client):
        """معالجة اتصال عميل"""
        username = None
        try:
            # استقبال اسم المستخدم
            client.send("اسم_المستخدم".encode('utf-8'))
            username = client.recv(1024).decode('utf-8').strip()
            
            if not username:
                return
            
            # التحقق من عدم تكرار الاسم
            if username in self.usernames:
                client.send("❌ اسم المستخدم مستخدم بالفعل".encode('utf-8'))
                client.close()
                return
            
            # تسجيل المستخدم
            self.clients[client] = username
            self.usernames[username] = client
            
            # إرسال رسالة ترحيب
            welcome = f"🎉 {username} انضم إلى الدردشة!"
            self.broadcast_message(welcome)
            print(f"👤 {username} انضم ({len(self.clients)} مستخدمين)")
            
            # إرسال معلومات الاتصال
            info = {
                'type': 'connection_info',
                'file_port': self.port + 1,
                'file_server_ip': self.host
            }
            client.send(json.dumps(info).encode('utf-8'))
            
            # استقبال الرسائل
            while True:
                try:
                    message = client.recv(1024).decode('utf-8')
                    
                    if not message:
                        break
                    
                    if message.startswith('/'):
                        self.handle_client_command(client, username, message)
                    elif message.startswith('FILE_REQUEST:'):
                        # طلب ملف من مستخدم آخر
                        self.handle_file_request(client, username, message)
                    else:
                        # رسالة عادية
                        full_message = f"{username}: {message}"
                        print(f"💬 {full_message}")
                        self.broadcast_message(full_message, sender=username)
                        
                except Exception as e:
                    print(f"❌ خطأ في معالجة الرسالة: {e}")
                    break
        
        except Exception as e:
            print(f"❌ خطأ في اتصال العميل: {e}")
        finally:
            if username:
                self.remove_client(client, username)
    
    def handle_file_request(self, client, username, message):
        """معالجة طلب ملف بين مستخدمين"""
        try:
            # استخراج معلومات الطلب
            parts = message.split(':')
            if len(parts) >= 4:
                target_user = parts[1]
                filename = parts[2]
                file_port = int(parts[3])
                
                if target_user in self.usernames:
                    target_client = self.usernames[target_user]
                    
                    # إرسال طلب الاستقبال للمستخدم الهدف
                    request = f"FILE_OFFER:{username}:{filename}:{file_port}"
                    target_client.send(request.encode('utf-8'))
                    
                    client.send(f"📤 تم إرسال طلب الملف إلى {target_user}".encode('utf-8'))
                else:
                    client.send(f"❌ المستخدم {target_user} غير متصل".encode('utf-8'))
        
        except Exception as e:
            print(f"❌ خطأ في طلب الملف: {e}")
            client.send("❌ فشل إرسال طلب الملف".encode('utf-8'))
    
    def remove_client(self, client, username=None):
        """إزالة عميل من النظام"""
        if client in self.clients:
            if not username:
                username = self.clients[client]
            
            del self.clients[client]
            
            if username in self.usernames:
                del self.usernames[username]
            
            try:
                client.close()
            except:
                pass
            
            leave_message = f"🚪 {username} غادر الدردشة"
            self.broadcast_message(leave_message)
            print(f"👋 {username} غادر ({len(self.clients)} مستخدمين باقون)")
    
    def calculate_file_hash(self, filepath):
        """حساب بصمة الملف"""
        sha256_hash = hashlib.sha256()
        with open(filepath, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        return sha256_hash.hexdigest()
    
    def make_filename_safe(self, filename):
        """جعل اسم الملف آمنًا للتخزين"""
        # استبدال الأحظر غير الآمنة
        safe_name = filename.replace('\\', '_').replace('/', '_')
        safe_name = safe_name.replace(':', '_').replace('*', '_')
        safe_name = safe_name.replace('?', '_').replace('"', '_')
        safe_name = safe_name.replace('<', '_').replace('>', '_')
        safe_name = safe_name.replace('|', '_')
        
        # إضافة الطابع الزمني لمنع التكرار
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        name, ext = os.path.splitext(safe_name)
        return f"{name}_{timestamp}{ext}"
    
    def format_size(self, size):
        """تنسيق حجم الملف"""
        for unit in ['بايت', 'كيلوبايت', 'ميجابايت', 'جيجابايت']:
            if size < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} تيرابايت"
    
    def start(self):
        """بدء تشغيل الخادم"""
        print("👂 في انتظار الاتصالات...")
        try:
            while True:
                client, address = self.server.accept()
                print(f"🔗 اتصال جديد من {address}")
                
                thread = threading.Thread(target=self.handle_client, args=(client,))
                thread.daemon = True
                thread.start()
                
        except KeyboardInterrupt:
            print("\n🛑 إيقاف الخادم...")
            for client in list(self.clients.keys()):
                try:
                    client.send("🔴 الخادم مغلق".encode('utf-8'))
                    client.close()
                except:
                    pass
            self.server.close()
            self.file_server.close()
            print("✅ تم إغلاق الخادم")

if __name__ == "__main__":
    server = خادم_الدردشة_المتقدم()
    server.start()
