import os
import json

from flask import Flask, render_template, request, redirect, url_for, flash
import ipfshttpclient
from werkzeug.utils import secure_filename

# --- MONKEYPATCH secp256k1 ANTES de importar sawtooth_signing ---
import secp256k1 as _secp256k1_mod

# se a versão instalada não tiver ALL_FLAGS, definimos algo neutro
if not hasattr(_secp256k1_mod, "ALL_FLAGS"):
    _secp256k1_mod.ALL_FLAGS = 0

# guardamos a classe original
_OrigPrivateKey = _secp256k1_mod.PrivateKey

# patched PrivateKey que aceita ctx e flags (mas ignora)
class PatchedPrivateKey(_OrigPrivateKey):
    def __init__(self, *args, ctx=None, flags=0, **kwargs):
        # a lib nova não usa ctx/flags, então ignoramos
        super().__init__(*args, **kwargs)
        # só para satisfazer sawtooth_signing se alguém olhar .ctx
        self.ctx = ctx

# substitui no módulo secp256k1
_secp256k1_mod.PrivateKey = PatchedPrivateKey

# Base usada pelo sawtooth_signing (precisa aceitar ctx e flags também)
if not hasattr(_secp256k1_mod, "Base"):
    class Base(PatchedPrivateKey):
        def __init__(self, *args, ctx=None, flags=0, **kwargs):
            super().__init__(*args, ctx=ctx, flags=flags, **kwargs)

    _secp256k1_mod.Base = Base

# agora é seguro importar sawtooth_signing e o client
from sawtooth_signing import create_context
from client.dapp import PIBITIClient

app = Flask(__name__)
app.secret_key = 'supersecretkey'
app.config['UPLOAD_FOLDER'] = './uploads'
app.config['DOWNLOAD_FOLDER'] = './static/downloads'
app.config['KEYS_FOLDER'] = './keys'

REST_API_URL = 'http://localhost:8008'
FAMILY_CONTROLLER = 'FAMILY_CONTROLLER'
FAMILY_RECORD = 'FAMILY_RECORD'

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['DOWNLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['KEYS_FOLDER'], exist_ok=True)

# contexto global para geração de chaves secp256k1 (sem docker)
_context = create_context('secp256k1')


def ensure_key_exists(cpf: str):
    priv_path = os.path.join(app.config['KEYS_FOLDER'], f'{cpf}.priv')
    pub_path = os.path.join(app.config['KEYS_FOLDER'], f'{cpf}.pub')

    # se já existem, não faz nada
    if os.path.exists(priv_path) and os.path.exists(pub_path):
        return

    # gera chave privada aleatória com o contexto do Sawtooth
    private_key = _context.new_random_private_key()
    public_key = _context.get_public_key(private_key)

    # salva em hex, que é o formato que o Sawtooth espera
    with open(priv_path, "w") as f:
        f.write(private_key.as_hex())

    with open(pub_path, "w") as f:
        f.write(public_key.as_hex())

    print(f"[keys] Arquivos gerados: {priv_path}, {pub_path}")


def get_client(cpf, family_name):
    ensure_key_exists(cpf)
    key_path = os.path.join(app.config['KEYS_FOLDER'], f'{cpf}.priv')
    return PIBITIClient(baseUrl=REST_API_URL, keyFile=key_path, family_name=family_name, cpf=cpf)


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        cpf = request.form['cpf']
        name = request.form['name']
        tipo = request.form['tipo']

        client = get_client(cpf, FAMILY_CONTROLLER)

        payload = {
            "action": "add",
            "type": tipo,
            "body": {
                "cpf": cpf,
                "name": name
            }
        }
        try:
            client._wrap_and_send(payload)
            flash(f'{tipo.title()} cadastrado com sucesso!', 'success')
        except Exception as e:
            flash(f'Erro ao cadastrar: {str(e)}', 'danger')

        return redirect(url_for('index'))

    return render_template('register.html')


@app.route('/record', methods=['GET', 'POST'])
def record():
    if request.method == 'POST':
        cpf = request.form['cpf']
        id_record = request.form['id_record']
        title = request.form['title']
        file = request.files['file']

        if not file:
            flash('Nenhum arquivo selecionado', 'danger')
            return redirect(request.url)

        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)

        try:
            client_ipfs = ipfshttpclient.connect()
            result = client_ipfs.add(filepath)
            bundle_hash = result['Hash']

            client = get_client(cpf, FAMILY_RECORD)
            payload = {
                "action": "add",
                "patient_cpf": cpf,
                "body": {
                    "id_record": id_record,
                    "title": title,
                    "bundle_hash": bundle_hash
                }
            }
            client._wrap_and_send(payload)

            flash('Prontuário enviado e registrado com sucesso!', 'success')
        except Exception as e:
            flash(f'Erro ao registrar prontuário: {str(e)}', 'danger')

        return redirect(url_for('index'))

    return render_template('record.html')


@app.route('/view_record', methods=['GET', 'POST'])
def view_record():
    filename = None
    if request.method == 'POST':
        ipfs_hash = request.form['hash']
        try:
            client_ipfs = ipfshttpclient.connect()
            file_bytes = client_ipfs.cat(ipfs_hash)
            filename = f"{ipfs_hash}.pdf"
            file_path = os.path.join(app.config['DOWNLOAD_FOLDER'], filename)
            with open(file_path, 'wb') as f:
                f.write(file_bytes)
            flash('Prontuário baixado com sucesso!', 'success')
        except Exception as e:
            flash(f'Erro ao baixar prontuário: {str(e)}', 'danger')
    return render_template('view_record.html', filename=filename)


@app.route('/request_record', methods=['GET', 'POST'])
def request_record():
    if request.method == 'POST':
        doctor_cpf = request.form['doctor_cpf']
        patient_cpf = request.form['patient_cpf']
        id_record = request.form['id_record']
        id_request = request.form['id_request']

        try:
            client = get_client(doctor_cpf, FAMILY_RECORD)
            payload = {
                "action": "request",
                "patient_cpf": patient_cpf,
                "body": {
                    "id_record": id_record,
                    "doctor_cpf": doctor_cpf,
                    "id_request": id_request
                }
            }
            client._wrap_and_send(payload)
            flash('Solicitação enviada com sucesso!', 'success')
        except Exception as e:
            flash(f'Erro ao solicitar: {str(e)}', 'danger')

        return redirect(url_for('index'))

    return render_template('request_record.html')


@app.route('/grant_access', methods=['GET', 'POST'])
def grant_access():
    if request.method == 'POST':
        patient_cpf = request.form['patient_cpf']
        doctor_cpf = request.form['doctor_cpf']
        id_record = request.form['id_record']
        id_request = request.form['id_request']
        status = int(request.form['status'])

        try:
            client = get_client(patient_cpf, FAMILY_RECORD)
            payload = {
                "action": "grant",
                "patient_cpf": patient_cpf,
                "body": {
                    "id_record": id_record,
                    "doctor_cpf": doctor_cpf,
                    "id_request": id_request,
                    "request_status": status
                }
            }
            client._wrap_and_send(payload)
            flash('Resposta enviada com sucesso!', 'success')
        except Exception as e:
            flash(f'Erro ao responder: {str(e)}', 'danger')

        return redirect(url_for('index'))

    return render_template('grant_access.html')


if __name__ == '__main__':
    app.run(debug=True)
