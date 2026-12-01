import base64
import html
import re

import gridfs
import streamlit as st
from bson import ObjectId
from pymongo import MongoClient

st.set_page_config(page_title="CineMongo", layout="wide", initial_sidebar_state="collapsed")


@st.cache_resource
def conectar():
    db = MongoClient(st.secrets["MONGO_URI"])["catalogo_db"]
    return db, gridfs.GridFS(db)


db, fs = conectar()


@st.cache_data(show_spinner=False)
def poster(poster_id):
    # lê o pôster no GridFS e devolve como texto base64, pronto para usar no HTML
    if not poster_id:
        return ""
    dados = fs.get(ObjectId(poster_id)).read()
    return "data:image/jpeg;base64," + base64.b64encode(dados).decode()


# ---------------------------------------------------------------- visual (CSS)
st.markdown("""
<style>
.stApp {background: #141414;}
header[data-testid="stHeader"] {background: transparent;}
.block-container {padding-top: 1.2rem; max-width: 100%;}
.logo {color: #E50914; font-size: 2.3rem; font-weight: 900; letter-spacing: 2px;}
.fileira-titulo {color: #e5e5e5; font-size: 1.25rem; font-weight: 700; margin: 20px 0 4px;}
.fileira {display: flex; gap: 10px; overflow-x: auto; padding: 10px 4px 16px; scroll-snap-type: x mandatory;}
.fileira::-webkit-scrollbar {height: 8px;}
.fileira::-webkit-scrollbar-thumb {background: #555; border-radius: 4px;}
.grade {display: flex; flex-wrap: wrap; gap: 14px; padding: 10px 4px;}
.card {position: relative; flex: 0 0 auto; width: 160px; height: 225px; border-radius: 6px;
       overflow: hidden; scroll-snap-align: start; background: #333; transition: transform .25s;}
.card:hover {transform: scale(1.07); z-index: 2;}
.card img {width: 160px; height: 225px; object-fit: cover; display: block;}
.card .sem-poster {color: #ccc; padding: 12px; font-weight: 700;}
.card .info {position: absolute; left: 0; right: 0; bottom: 0; padding: 30px 8px 8px; color: #fff;
             font-size: .72rem; line-height: 1.3; opacity: 0; transition: opacity .25s;
             background: linear-gradient(transparent, rgba(0,0,0,.95) 35%);}
.card:hover .info {opacity: 1;}
.card .info b {display: block; font-size: .85rem; margin-bottom: 2px;}
.nota {color: #46d369; font-weight: 700;}
a.link-card, a.link-card:hover {text-decoration: none; color: inherit;}
.destaque {display: flex; gap: 32px; align-items: center; padding: 28px; border-radius: 10px;
           background: linear-gradient(90deg, #000 0%, #222 100%); margin: 8px 0 6px;}
.destaque img {width: 230px; border-radius: 8px; box-shadow: 0 8px 30px rgba(0,0,0,.6);}
.destaque h1 {color: #fff; font-size: 2.4rem; margin: 0 0 10px;}
.destaque p {color: #ddd; max-width: 760px; font-size: 1rem;}
.tag {display: inline-block; border: 1px solid #777; color: #ccc; border-radius: 3px;
      padding: 1px 7px; margin: 0 6px 6px 0; font-size: .78rem;}
.botao {display: inline-block; background: #fff; color: #000 !important; padding: 7px 20px;
        border-radius: 4px; font-weight: 700; text-decoration: none; margin-top: 8px;}
.rodape {color: #777; font-size: .75rem; margin-top: 30px;}
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------- peças de HTML
def card(t):
    img = poster(str(t["poster_id"])) if t.get("poster_id") else ""
    capa = f'<img src="{img}" alt="">' if img else f'<div class="sem-poster">{html.escape(t["titulo"])}</div>'
    nota = f'★ {t["nota"]}' if t.get("nota") else "★ –"
    return (
        f'<a class="link-card" href="?titulo={t["tvmaze_id"]}" target="_self"><div class="card">{capa}'
        f'<div class="info"><b>{html.escape(t["titulo"])}</b>'
        f'<span class="nota">{nota}</span> · {t.get("ano") or ""}<br>'
        f'{html.escape(", ".join(t["generos"]))}</div></div></a>'
    )


def fileira(titulo, titulos):
    if not titulos:
        return
    cards = "".join(card(t) for t in titulos)
    st.markdown(f'<div class="fileira-titulo">{titulo}</div><div class="fileira">{cards}</div>',
                unsafe_allow_html=True)


def destaque(t, completo=False):
    img = poster(str(t["poster_id"])) if t.get("poster_id") else ""
    sinopse = t.get("sinopse") or "Sem sinopse."
    if not completo and len(sinopse) > 300:
        sinopse = sinopse[:300].rsplit(" ", 1)[0] + "…"
    tags = "".join(f'<span class="tag">{html.escape(g)}</span>' for g in t["generos"])
    extras = " · ".join(str(x) for x in [t.get("ano"), t.get("idioma"), t.get("emissora"), t.get("status")] if x)
    nota = f'<span class="nota">★ {t["nota"]}</span> · ' if t.get("nota") else ""
    botao = ('<a class="botao" href="?" target="_self">← Voltar ao catálogo</a>' if completo else
             f'<a class="botao" href="?titulo={t["tvmaze_id"]}" target="_self">ⓘ Mais informações</a>')
    capa = f'<img src="{img}" alt="">' if img else ""
    st.markdown(
        f'<div class="destaque">{capa}<div>'
        f'<h1>{html.escape(t["titulo"])}</h1><div>{tags}</div>'
        f'<p>{nota}{html.escape(extras)}</p><p>{html.escape(sinopse)}</p>{botao}</div></div>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------- página
st.markdown('<div class="logo">CINEMONGO</div>', unsafe_allow_html=True)
busca = st.text_input("Buscar", placeholder="Buscar por título…", label_visibility="collapsed")
escolhido = st.query_params.get("titulo")

if busca:
    # 1. Busca por título (parte do nome, sem diferenciar maiúsculas)
    filtro = {"titulo": {"$regex": re.escape(busca), "$options": "i"}}
    resultados = list(db.titulos.find(filtro).sort("nota", -1).limit(40))
    st.markdown(f'<div class="fileira-titulo">{len(resultados)} resultado(s) para “{html.escape(busca)}”</div>',
                unsafe_allow_html=True)
    st.markdown('<div class="grade">' + "".join(card(t) for t in resultados) + "</div>",
                unsafe_allow_html=True)

elif escolhido:
    # 2. Página de detalhes de um título
    t = db.titulos.find_one({"tvmaze_id": int(escolhido)})
    if t:
        destaque(t, completo=True)
        parecidos = list(db.titulos.find({"generos": t["generos"][0], "_id": {"$ne": t["_id"]}})
                         .sort("nota", -1).limit(20))
        fileira("Títulos parecidos", parecidos)
    else:
        st.warning("Título não encontrado.")

else:
    # 3. Página inicial: destaque + fileiras por categoria
    principal = db.titulos.find_one({"sinopse": {"$ne": ""}}, sort=[("peso", -1), ("nota", -1)])
    if principal:
        destaque(principal)

    fileira("Em alta", list(db.titulos.find().sort("peso", -1).limit(20)))
    fileira("Mais bem avaliados", list(db.titulos.find({"nota": {"$ne": None}}).sort("nota", -1).limit(20)))

    categorias = db.titulos.aggregate([
        {"$unwind": "$generos"},
        {"$group": {"_id": "$generos", "total": {"$sum": 1}}},
        {"$match": {"total": {"$gte": 5}}},
        {"$sort": {"total": -1}},
    ])
    for cat in categorias:
        fileira(cat["_id"], list(db.titulos.find({"generos": cat["_id"]}).sort("nota", -1).limit(20)))

st.markdown('<div class="rodape">Dados e imagens: TVmaze.com (CC BY-SA). Projeto de aula.</div>',
            unsafe_allow_html=True)
