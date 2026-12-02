"""The words on the customer's screens, in English and Bahasa Malaysia (PDPA s.7(3): notice and choices in both).
The staff screens are in English only.
"""

WORDS = {
    "en": {
        # signing in
        "brand": "Riverside Gadgets Support",
        "tab_login": "Log in", "tab_create": "Create account", "tab_forgot": "Forgot password",
        "email": "E-mail address", "password": "Password", "confirm": "Type the password again",
        "show_password": "The eye icon in each password box",
        "login": "Log in", "forgot_link": "Forgot password?", "back_login": "← Back to log in",
        "create_intro": "Read the privacy notice, then fill in the form. We e-mail you a 6-digit code to confirm the "
                        "address.",
        "notice_read": "I have read the privacy notice.",
        "notice_needed": "Please tick that you have read the privacy notice.",
        "password_rule": "At least {n} characters.",
        "send_code": "Create account: send me a code",
        "code_sent": "We sent a 6-digit code to {email}. It works for {minutes} minutes.",
        "code": "6-digit code", "confirm_code": "Confirm and create my account", "start_again": "Start again",
        "exists": "Email existed in the system. Please Log in.",
        "exists_reset": "Forgot password? Click here to reset password.",
        "forgot_intro": "Type the e-mail address of your account. If it has an account, we e-mail you a link to choose "
                        "a new password. The link works once, for {minutes} minutes.",
        "send_link": "E-mail me a reset link",
        "link_sent": "If {email} has an account, a reset link is on its way. Check your inbox and spam folder.",
        "reset_title": "Choose a new password", "new_password": "New password", "save_password": "Save new password",
        "reset_done": "Your password is changed, and every browser that was signed in has been signed out. "
                      "Please log in.",
        "reset_bad": "This link has expired or was already used.",
        "go_login": "Go to log in",
        "ended": "You were signed out. Please log in again.",
        "sign_out": "Sign out",
        "signed_in_as": "Signed in as {email}",
        # chat
        "nav_chat": "Support chat", "nav_requests": "My requests", "nav_account": "Account and privacy",
        "chat_title": "How can we help?",
        "chat_intro": "Everyday questions are answered here at once. Requests that need our team (refunds, damaged "
                      "items, missing parcels) are answered by e-mail.",
        "ai_off": "The AI chat is off, so every message goes to our staff, who reply by e-mail. You can turn the AI "
                  "chat on under Account and privacy.",
        "which_order": "Which order is this about?", "no_order": "No particular order",
        "no_orders": "We found no orders for {email}.",
        "type_here": "Type your question",
        "thinking": "Looking into it...",
        "clear_chat": "Clear the chat",
        "routed_auto": "E-mailed to you",
        "routed_ack": "Acknowledgement e-mailed to you",
        # my requests
        "requests_title": "My requests",
        "requests_none": "You have no support requests yet. Questions answered in the chat are not listed here.",
        "status": {"pending": "With our team", "follow_up": "Received, our team is checking",
                   "sent": "Answered by e-mail", "approved": "Answered by e-mail", "edited": "Answered by e-mail",
                   "closed": "Answered by e-mail", "rejected": "Passed to a team lead", "sending": "Sending",
                   "answered": "Answered in the chat"},
        "your_message": "Your message", "ack_sent": "Acknowledgement we e-mailed", "reply_sent": "Our reply",
        # account
        "account_title": "Account and privacy",
        "ai_on_now": "The AI chat is ON.", "ai_off_now": "The AI chat is OFF: staff answer your messages.",
        "turn_on": "Turn on the AI chat", "withdraw": "Withdraw my consent (turn the AI chat off)",
        "turned_on": "The AI chat is on.", "withdrawn": "Consent withdrawn. The AI chat is off.",
        "notice": "Privacy notice",
        "prepare_data": "Prepare my data", "download": "Download my data (JSON)",
        "delete_title": "Delete my account",
        "delete_intro": "This deletes your account, your support requests and your consent records. It cannot be "
                        "undone. To confirm, type your password again.",
        "delete_sure": "Yes, delete my account", "delete": "Delete my account",
        "deleted": "Your account was deleted.",
        "setup": "This page is not set up yet. Run: python backend/manage.py check-db",
    },
    "ms": {
        "brand": "Sokongan Riverside Gadgets",
        "tab_login": "Log masuk", "tab_create": "Buka akaun", "tab_forgot": "Lupa kata laluan",
        "email": "Alamat e-mel", "password": "Kata laluan", "confirm": "Taip kata laluan sekali lagi",
        "show_password": "Tunjukkan apa yang saya taip",
        "login": "Log masuk", "forgot_link": "Lupa kata laluan?", "back_login": "← Kembali ke log masuk",
        "create_intro": "Baca notis privasi, kemudian isi borang. Kami akan menghantar kod 6 digit ke e-mel anda untuk "
                        "mengesahkan alamat itu.",
        "notice_read": "Saya telah membaca notis privasi.",
        "notice_needed": "Sila tandakan bahawa anda telah membaca notis privasi.",
        "password_rule": "Sekurang-kurangnya {n} aksara.",
        "send_code": "Buka akaun: hantar kod kepada saya",
        "code_sent": "Kami telah menghantar kod 6 digit ke {email}. Kod sah selama {minutes} minit.",
        "code": "Kod 6 digit", "confirm_code": "Sahkan dan buka akaun saya", "start_again": "Mula semula",
        "exists": "E-mel sudah wujud dalam sistem. Sila log masuk.",
        "exists_reset": "Lupa kata laluan? Klik di sini untuk set semula kata laluan.",
        "forgot_intro": "Taip alamat e-mel akaun anda. Jika ada akaun, kami akan menghantar pautan untuk memilih kata "
                        "laluan baharu. Pautan sah sekali sahaja, selama {minutes} minit.",
        "send_link": "Hantar pautan set semula",
        "link_sent": "Jika {email} mempunyai akaun, pautan set semula sedang dihantar. Semak peti masuk dan folder "
                     "spam anda.",
        "reset_title": "Pilih kata laluan baharu", "new_password": "Kata laluan baharu",
        "save_password": "Simpan kata laluan baharu",
        "reset_done": "Kata laluan anda telah ditukar, dan semua pelayar yang log masuk telah dilog keluar. "
                      "Sila log masuk.",
        "reset_bad": "Pautan ini telah tamat tempoh atau sudah digunakan.",
        "go_login": "Pergi ke log masuk",
        "ended": "Anda telah dilog keluar. Sila log masuk semula.",
        "sign_out": "Log keluar",
        "signed_in_as": "Log masuk sebagai {email}",
        "nav_chat": "Sembang sokongan", "nav_requests": "Permintaan saya", "nav_account": "Akaun dan privasi",
        "chat_title": "Apa yang boleh kami bantu?",
        "chat_intro": "Soalan harian dijawab di sini dengan segera. Permintaan yang memerlukan pasukan kami (bayaran "
                      "balik, barang rosak, bungkusan hilang) dijawab melalui e-mel.",
        "ai_off": "Sembang AI dimatikan, jadi setiap mesej dihantar kepada kakitangan kami, yang akan membalas melalui "
                  "e-mel. Anda boleh menghidupkan sembang AI di Akaun dan privasi.",
        "which_order": "Pesanan yang mana?", "no_order": "Tiada pesanan tertentu",
        "no_orders": "Kami tidak menjumpai pesanan untuk {email}.",
        "type_here": "Taip soalan anda",
        "thinking": "Sedang disemak...",
        "clear_chat": "Kosongkan sembang",
        "routed_auto": "Dihantar ke e-mel anda",
        "routed_ack": "Pengesahan penerimaan dihantar ke e-mel anda",
        "requests_title": "Permintaan saya",
        "requests_none": "Anda belum mempunyai permintaan sokongan. Soalan yang dijawab dalam sembang tidak "
                         "disenaraikan di sini.",
        "status": {"pending": "Dengan pasukan kami", "follow_up": "Diterima, pasukan kami sedang menyemak",
                   "sent": "Dijawab melalui e-mel", "approved": "Dijawab melalui e-mel",
                   "edited": "Dijawab melalui e-mel", "closed": "Dijawab melalui e-mel",
                   "rejected": "Diserahkan kepada ketua pasukan", "sending": "Sedang dihantar",
                   "answered": "Dijawab dalam sembang"},
        "your_message": "Mesej anda", "ack_sent": "Pengesahan yang kami e-melkan", "reply_sent": "Jawapan kami",
        "account_title": "Akaun dan privasi",
        "ai_on_now": "Sembang AI DIHIDUPKAN.", "ai_off_now": "Sembang AI DIMATIKAN: kakitangan menjawab mesej anda.",
        "turn_on": "Hidupkan sembang AI", "withdraw": "Tarik balik persetujuan (matikan sembang AI)",
        "turned_on": "Sembang AI dihidupkan.", "withdrawn": "Persetujuan ditarik balik. Sembang AI dimatikan.",
        "notice": "Notis privasi",
        "prepare_data": "Sediakan data saya", "download": "Muat turun data saya (JSON)",
        "delete_title": "Padam akaun saya",
        "delete_intro": "Ini memadam akaun anda, permintaan sokongan dan rekod persetujuan anda. Tindakan ini tidak "
                        "boleh dibatalkan. Untuk mengesahkan, taip kata laluan anda sekali lagi.",
        "delete_sure": "Ya, padam akaun saya", "delete": "Padam akaun saya",
        "deleted": "Akaun anda telah dipadam.",
        "setup": "Halaman ini belum disediakan. Jalankan: python backend/manage.py check-db",
    },
}


def words(language: str) -> dict:
    return WORDS.get(language, WORDS["en"])
