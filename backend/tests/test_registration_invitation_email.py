"""The first-time password link must be clear, bilingual and non-leaking."""
from email_delivery import account_email_content,account_action_link

def test_english_invitation_is_real_first_login_not_password_reset():
 link='https://rteq.example/first-login#token='+'X'*40
 subject,text,html=account_email_content('invite','Alex',link,'en')
 assert 'Activate your existing customer account' in subject
 assert 'Create your personal password' in text
 assert link in text
 assert '48 hours' in text
 assert '\\n' not in text
 assert 'password' in html.lower()

def test_greek_invitation_and_email_match_proof_are_separate():
 link='https://rteq.example/first-login#token='+'X'*40
 subject,text,html=account_email_content('invite','Μαρία',link,'el')
 assert 'Ενεργοποίηση λογαριασμού' in subject
 assert 'Δημιουργία κωδικού' in html
 assert '48 ώρες' in text
 match_subject,proof_text,proof_html=account_email_content(
  'match_verify','Μαρία','https://rteq.example/registration-match/verify-email#token='+'Y'*40,'el')
 assert 'Επιβεβαίωση' in match_subject
 assert 'έγκριση διαχειριστή' in proof_text
 assert 'Δημιουργία κωδικού' not in proof_text

def test_action_link_token_is_only_in_fragment_not_url_query():
 link=account_action_link('/first-login','T'*40,{'PUBLIC_APP_URL':'https://rteq.example'})
 assert link=='https://rteq.example/first-login#token='+'T'*40
 assert '?' not in link
