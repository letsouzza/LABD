

import html
import io
import re
import unicodedata

import gridfs
import requests
import streamlit as st
from bson import ObjectId
from gridfs.errors import NoFile
from PIL import Image, ImageDraw, ImageOps
from pymongo import MongoClient
from pymongo.errors import PyMongoError


st.set_page_config(
    page_title="Biblioteca | Catálogo de livros",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="collapsed",
)

@st.cache_resource
def conectar():
    cliente = MongoClient(
        st.secrets["MONGO_URI"],
        serverSelectionTimeoutMS=5000,
    )
    cliente.admin.command("ping")
    banco = cliente["livros_db"]
    return banco, gridfs.GridFS(banco)


try:
    db, fs = conectar()
except (PyMongoError, KeyError) as erro:
    st.error(f"Não foi possível conectar ao MongoDB. Verifique MONGO_URI: {erro}")
    st.stop()


@st.cache_data(show_spinner=False)
def carregar_capa(capa_id):
    try:
        dados = fs.get(ObjectId(capa_id)).read()
    except NoFile:
        return None

    with Image.open(io.BytesIO(dados)) as imagem:
        capa = ImageOps.pad(
            imagem.convert("RGB"),
            (300, 450),
            color="#141414",
        )
    saida = io.BytesIO()
    capa.save(saida, format="JPEG", quality=90)
    return saida.getvalue()


@st.cache_data(ttl=3600, show_spinner=False)
def buscar_detalhes_openlibrary(chave):
    resposta = requests.get(f"https://openlibrary.org{chave}.json", timeout=15)
    resposta.raise_for_status()
    return resposta.json()


@st.cache_data(ttl=3600, show_spinner=False)
def buscar_edicao_openlibrary(chave):
    resposta = requests.get(
        f"https://openlibrary.org{chave}/editions.json",
        params={"limit": 1},
        timeout=15,
    )
    resposta.raise_for_status()
    edicoes = resposta.json().get("entries", [])
    return edicoes[0] if edicoes else {}


def normalizar_busca(valor):
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    sem_acentos = "".join(caractere for caractere in texto if not unicodedata.combining(caractere))
    return re.findall(r"\w+", sem_acentos.casefold(), flags=re.UNICODE)


def gerar_placeholder():
    imagem = Image.new("RGB", (300, 450), "#24212e")
    desenho = ImageDraw.Draw(imagem)
    desenho.rounded_rectangle((70, 90, 230, 300), radius=12, fill="#7C5CFC")
    desenho.rectangle((85, 105, 215, 285), fill="#33265f")
    desenho.line((150, 110, 150, 280), fill="#c9bcff", width=4)
    desenho.text((68, 330), "CAPA INDISPONIVEL", fill="#f4f0ff")
    saida = io.BytesIO()
    imagem.save(saida, format="JPEG", quality=90)
    return saida.getvalue()


CAPA_PLACEHOLDER = gerar_placeholder()


@st.cache_resource
def garantir_indices_busca():
    for livro in db.livros.find(
        {"termos_busca": {"$exists": False}},
        {"titulo": 1, "autores": 1},
    ):
        texto = " ".join(
            [str(livro.get("titulo") or "")]
            + [str(autor) for autor in (livro.get("autores") or [])]
        )
        termos = normalizar_busca(texto)
        db.livros.update_one(
            {"_id": livro["_id"]},
            {"$set": {"termos_busca": sorted(set(termos))}},
        )
    db.livros.create_index("termos_busca")
    db.livros.create_index("assuntos")
    db.livros.create_index("titulo")


try:
    garantir_indices_busca()
except PyMongoError as erro:
    st.error(f"Não foi possível preparar a busca do catálogo: {erro}")
    st.stop()


st.markdown(
    """
    <style>
    .stApp {background: #141414;}
    header[data-testid="stHeader"] {background: transparent;}
    .block-container {padding-top: 1.2rem; max-width: 100%;}
    .marca {display:flex; align-items:center; gap:12px; margin-bottom:16px;}
    .marca svg {width:48px; height:48px; flex:none;}
    .marca strong {color:#f4f0ff; font-size:1.35rem; font-weight:850; letter-spacing:1px;}
    .marca small {display:block; color:#aaa; font-size:.62rem; letter-spacing:2px; margin-top:3px;}
    div[data-testid="stImage"] img {
        border-radius:5px;
        object-fit:contain;
        aspect-ratio:2 / 3;
    }
    .stButton button {
        min-height:2rem;
        border-radius:999px;
        border:1px solid #51466f;
        transition:all .2s ease;
    }
    .stButton button:hover {border-color:#9b82ff; color:#d8ccff;}
    h1, h2, h3 {letter-spacing:-.02em;}
    .tag {
        display:inline-block;
        margin:0 .35rem .35rem 0;
        padding:.25rem .65rem;
        border:1px solid #554782;
        border-radius:999px;
        color:#d8ccff;
        font-size:.8rem;
    }
    .rodape {color:#888; font-size:.8rem; margin-top:32px;}
    @media (max-width: 700px) {
        .block-container {padding:1rem .75rem;}
        .marca strong {font-size:1.05rem;}
        .marca small {font-size:.55rem; letter-spacing:1px;}
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def alterar_favorito(livro):
    favorito = not bool(livro.get("favorito", False))
    try:
        db.livros.update_one(
            {"_id": livro["_id"]},
            {"$set": {"favorito": favorito}},
        )
    except PyMongoError as erro:
        st.error(f"Não foi possível atualizar o favorito: {erro}")
        st.stop()
    st.rerun()


def exibir_card(livro, fileira):
    id_livro = str(livro["_id"])
    dados_capa = CAPA_PLACEHOLDER
    if livro.get("capa_id"):
        try:
            dados_capa = carregar_capa(str(livro["capa_id"])) or CAPA_PLACEHOLDER
        except (PyMongoError, ValueError, OSError, Image.DecompressionBombError) as erro:
            st.warning(f"Capa indisponível para {livro.get('titulo', 'este livro')}: {erro}")

    with st.container(width=158):
        st.image(
            io.BytesIO(dados_capa),
            width=145,
            link=f"?livro={id_livro}",
            alt=livro.get("titulo") or "Capa de livro",
        )
        titulo = html.escape(livro.get("titulo") or "Sem título").replace("\n", " ")
        st.markdown(f"**{titulo}**")
        autores = livro.get("autores") or []
        if autores:
            st.caption(", ".join(autores[:2]))
        if livro.get("ano"):
            st.caption(str(livro["ano"]))
        icone = "❤️" if livro.get("favorito") else "♡"
        acao = "Remover dos favoritos" if livro.get("favorito") else "Favoritar livro"
        if st.button(icone, key=f"favorito-{fileira}-{id_livro}", help=acao):
            alterar_favorito(livro)


def exibir_fileira(titulo, livros):
    if not livros:
        return
    st.subheader(titulo)
    with st.container(horizontal=True, wrap=False, gap="small"):
        for livro in livros:
            exibir_card(livro, titulo)


def exibir_destaque(livro):
    capa = CAPA_PLACEHOLDER
    if livro.get("capa_id"):
        try:
            capa = carregar_capa(str(livro["capa_id"])) or CAPA_PLACEHOLDER
        except (PyMongoError, ValueError, OSError, Image.DecompressionBombError) as erro:
            st.warning(f"Capa indisponível: {erro}")

    with st.container(border=True):
        esquerda, direita = st.columns([1, 3])
        with esquerda:
            st.image(io.BytesIO(capa), use_container_width=True)
        with direita:
            st.caption("DESTAQUE DA BIBLIOTECA")
            st.title(livro.get("titulo") or "Sem título")
            autores = ", ".join(livro.get("autores") or []) or "Autor desconhecido"
            detalhes = [autores]
            if livro.get("ano"):
                detalhes.append(str(livro["ano"]))
            st.write(" · ".join(detalhes))
            assuntos = livro.get("assuntos") or []
            if assuntos:
                tags = "".join(
                    f'<span class="tag">{html.escape(assunto)}</span>'
                    for assunto in assuntos[:4]
                )
                st.markdown(tags, unsafe_allow_html=True)
            descricao = normalizar_descricao(livro.get("descricao"))
            if descricao:
                st.write(descricao[:360].rsplit(" ", 1)[0] + ("…" if len(descricao) > 360 else ""))
            if st.button("Explorar este livro", key=f"destaque-{livro['_id']}"):
                st.query_params["livro"] = str(livro["_id"])
                st.rerun()


def normalizar_descricao(valor):
    if isinstance(valor, dict):
        valor = valor.get("value", "")
    return valor.strip() if isinstance(valor, str) else ""


def formatar_lista_api(valores):
    itens = []
    for valor in valores or []:
        if isinstance(valor, dict):
            valor = valor.get("name") or valor.get("key") or str(valor)
        if isinstance(valor, str) and valor.startswith("/languages/"):
            valor = valor.rsplit("/", 1)[-1]
        itens.append(str(valor))
    return ", ".join(itens[:8])


def exibir_detalhes(livro):
    if st.button("← Voltar ao catálogo"):
        st.query_params.clear()
        st.rerun()

    detalhes_api = {}
    try:
        detalhes_api = buscar_detalhes_openlibrary(livro["chave"])
    except (requests.RequestException, ValueError) as erro:
        st.warning(f"Não foi possível consultar detalhes adicionais da Open Library: {erro}")

    edicao_api = {}
    try:
        edicao_api = buscar_edicao_openlibrary(livro["chave"])
    except (requests.RequestException, ValueError) as erro:
        st.caption(f"Dados de edição não disponíveis no momento: {erro}")

    capa_id = livro.get("capa_id")
    esquerda, direita = st.columns([1, 3])
    with esquerda:
        dados_capa = CAPA_PLACEHOLDER
        if capa_id:
            try:
                dados_capa = carregar_capa(str(capa_id)) or CAPA_PLACEHOLDER
            except (PyMongoError, ValueError, OSError, Image.DecompressionBombError) as erro:
                st.warning(f"Capa indisponível: {erro}")
        st.image(io.BytesIO(dados_capa), use_container_width=True)

    with direita:
        st.title(livro.get("titulo") or "Sem título")
        icone_favorito = "❤️ Remover dos favoritos" if livro.get("favorito") else "♡ Favoritar"
        if st.button(icone_favorito, key=f"favorito-detalhe-{livro['_id']}"):
            alterar_favorito(livro)
        url_openlibrary = livro.get("url_openlibrary") or f"https://openlibrary.org{livro['chave']}"
        st.link_button("Abrir na Open Library", url_openlibrary)
        autores = livro.get("autores") or []
        if autores:
            st.write("**Autor(es):** " + ", ".join(autores))

        ano = livro.get("ano") or detalhes_api.get("first_publish_date")
        total_edicoes = livro.get("total_edicoes")
        metrica_ano, metrica_edicoes = st.columns(2)
        metrica_ano.metric("Primeira publicação", ano or "—")
        metrica_edicoes.metric("Edições catalogadas", total_edicoes or "—")

        editoras = formatar_lista_api(edicao_api.get("publishers"))
        idiomas = formatar_lista_api(edicao_api.get("languages"))
        if editoras:
            st.write(f"**Editora(s):** {editoras}")
        if idiomas:
            st.write(f"**Idioma(s):** {idiomas}")
        data_edicao = edicao_api.get("publish_date")
        if data_edicao:
            st.write(f"**Edição consultada:** {data_edicao}")

        assuntos = livro.get("assuntos") or []
        if assuntos:
            tags = "".join(
                f'<span class="tag">{html.escape(assunto)}</span>'
                for assunto in assuntos
            )
            st.markdown(tags, unsafe_allow_html=True)

        descricao = normalizar_descricao(detalhes_api.get("description"))
        if not descricao:
            descricao = normalizar_descricao(livro.get("descricao"))
        if descricao:
            st.subheader("Descrição")
            st.write(descricao)
        else:
            st.subheader("Sobre este livro")
            fallback = []
            if autores:
                fallback.append("Autor(es): " + ", ".join(autores))
            if ano:
                fallback.append(f"Ano de publicação: {ano}")
            if assuntos:
                fallback.append("Assuntos: " + ", ".join(assuntos))
            st.info(
                "A Open Library não disponibilizou uma descrição para esta obra. "
                + (" | ".join(fallback) if fallback else "Não há outros dados cadastrados.")
            )

        campos_extras = (
            ("Data da primeira publicação", "first_publish_date"),
            ("Local de publicação", "subject_places"),
            ("Pessoas relacionadas", "subject_people"),
            ("Períodos relacionados", "subject_times"),
        )
        for rotulo, campo in campos_extras:
            valor = detalhes_api.get(campo)
            if isinstance(valor, list):
                valor = ", ".join(str(item) for item in valor[:8])
            if valor:
                st.write(f"**{rotulo}:** {valor}")

        assuntos_api = detalhes_api.get("subjects") or []
        if assuntos_api:
            st.write("**Outros assuntos:** " + ", ".join(str(item) for item in assuntos_api[:12]))


try:
    metadados = list(db.livros.find({}, {"assuntos": 1, "autores": 1, "ano": 1}))
    categorias = sorted({
        assunto
        for livro in metadados
        for assunto in livro.get("assuntos", [])
        if assunto
    })
    autores_disponiveis = sorted({
        autor
        for livro in metadados
        for autor in (livro.get("autores") or [])
        if autor
    })
    anos_disponiveis = sorted(
        {str(livro["ano"]) for livro in metadados if livro.get("ano")},
        key=lambda ano: int(ano) if ano.isdigit() else 0,
        reverse=True,
    )
    total_favoritos = db.livros.count_documents({"favorito": True})
except PyMongoError as erro:
    st.error(f"Não foi possível carregar os filtros do catálogo: {erro}")
    st.stop()

col_marca, col_favoritos = st.columns([5, 1])
with col_marca:
    st.markdown(
        """
        <div class="marca">
          <svg viewBox="0 0 64 64" role="img" aria-label="Logo Biblioteca">
            <path d="M8 13c10-4 18-2 24 3v37c-6-5-14-7-24-3z"
                  fill="#7C5CFC" stroke="#C9BCFF" stroke-width="2"/>
            <path d="M56 13c-10-4-18-2-24 3v37c6-5 14-7 24-3z"
                  fill="#4B35A8" stroke="#C9BCFF" stroke-width="2"/>
            <path d="M13 21c6-2 11-1 15 1M13 29c6-2 11-1 15 1M51 21c-6-2-11-1-15 1M51 29c-6-2-11-1-15 1"
                  fill="none" stroke="#F4F0FF" stroke-width="2" stroke-linecap="round"/>
          </svg>
          <div><strong>BIBLIOTECA ABERTA</strong><small>HISTÓRIAS PARA DESCOBRIR</small></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
with col_favoritos:
    mostrar_favoritos = st.session_state.get("mostrar_favoritos", False)
    rotulo_favoritos = (
        "← Catálogo"
        if mostrar_favoritos
        else f"♡ Favoritos ({total_favoritos})"
    )
    if st.button(rotulo_favoritos, key="alternar-favoritos"):
        st.session_state["mostrar_favoritos"] = not mostrar_favoritos
        st.rerun()

col_categoria, col_autor, col_ano = st.columns([2, 2, 1.2])
with col_categoria:
    categoria = st.selectbox("Gênero / assunto", ["Todos"] + categorias)
with col_autor:
    autor_selecionado = st.selectbox("Autor", ["Todos"] + autores_disponiveis)
with col_ano:
    ano_selecionado = st.selectbox("Ano", ["Todos"] + anos_disponiveis)

col_busca, col_ordenacao = st.columns([4, 1.5])
with col_busca:
    busca = st.text_input(
        "Buscar",
        placeholder="Buscar título ou autor...",
    )
with col_ordenacao:
    rotulos_ordenacao = {
        "Título (A–Z)": [("titulo", 1)],
        "Título (Z–A)": [("titulo", -1)],
        "Ano mais recente": [("ano", -1), ("titulo", 1)],
        "Mais edições": [("total_edicoes", -1), ("titulo", 1)],
    }
    ordenacao = st.selectbox("Ordenar por", list(rotulos_ordenacao))

id_selecionado = st.query_params.get("livro")
if id_selecionado:
    try:
        livro_detalhe = db.livros.find_one({"_id": ObjectId(id_selecionado)})
    except (PyMongoError, ValueError) as erro:
        st.error(f"Não foi possível carregar o livro selecionado: {erro}")
        st.stop()
    if livro_detalhe:
        exibir_detalhes(livro_detalhe)
    else:
        st.warning("O livro selecionado não está mais no catálogo.")
        st.query_params.clear()
    st.stop()

filtro = {}
if categoria != "Todos":
    filtro["assuntos"] = categoria
if autor_selecionado != "Todos":
    filtro["autores"] = autor_selecionado
if ano_selecionado != "Todos":
    filtro["ano"] = int(ano_selecionado) if ano_selecionado.isdigit() else ano_selecionado
if mostrar_favoritos:
    filtro["favorito"] = True
termos_digitados = normalizar_busca(busca)
if termos_digitados:
    filtro["$and"] = [
        {"termos_busca": {"$regex": f"^{re.escape(termo)}"}}
        for termo in termos_digitados
    ]

filtros_ativos = bool(
    busca.strip()
    or categoria != "Todos"
    or autor_selecionado != "Todos"
    or ano_selecionado != "Todos"
    or mostrar_favoritos
)

if filtros_ativos:
    try:
        total_resultados = db.livros.count_documents(filtro)
    except PyMongoError as erro:
        st.error(f"Não foi possível contar os resultados: {erro}")
        st.stop()

    chave_filtros = (
        busca.strip(),
        categoria,
        autor_selecionado,
        ano_selecionado,
        mostrar_favoritos,
        ordenacao,
    )
    if st.session_state.get("chave_filtros") != chave_filtros:
        st.session_state["chave_filtros"] = chave_filtros
        st.session_state["pagina_resultados"] = 0

    tamanho_pagina = 24
    total_paginas = max(1, (total_resultados + tamanho_pagina - 1) // tamanho_pagina)
    pagina = min(st.session_state.get("pagina_resultados", 0), total_paginas - 1)
    st.session_state["pagina_resultados"] = pagina

    if mostrar_favoritos and not busca.strip() and categoria == "Todos":
        st.subheader(f"Seus livros favoritos ({total_resultados})")
    elif busca.strip():
        st.subheader(f"{total_resultados} resultado(s) para “{busca.strip()}”")
    else:
        st.subheader(f"Resultados: {total_resultados}")

    if total_resultados:
        col_anterior, col_pagina, col_proxima = st.columns([1, 1, 1])
        with col_anterior:
            if st.button("← Anterior", disabled=pagina == 0, key="pagina-anterior"):
                st.session_state["pagina_resultados"] = pagina - 1
                st.rerun()
        with col_pagina:
            st.caption(f"Página {pagina + 1} de {total_paginas}")
        with col_proxima:
            if st.button(
                "Próxima →",
                disabled=pagina + 1 >= total_paginas,
                key="pagina-proxima",
            ):
                st.session_state["pagina_resultados"] = pagina + 1
                st.rerun()

        try:
            livros = list(
                db.livros.find(filtro)
                .sort(rotulos_ordenacao[ordenacao])
                .skip(pagina * tamanho_pagina)
                .limit(tamanho_pagina)
            )
        except PyMongoError as erro:
            st.error(f"Não foi possível carregar os livros: {erro}")
            st.stop()
        exibir_fileira("Livros encontrados", livros)
    else:
        st.info("Nenhum livro encontrado. Tente remover algum filtro.")
else:
    try:
        if not metadados:
            st.info("O catálogo está vazio. Execute a carga de dados no notebook.")
        destaque = db.livros.find_one(
            {"descricao": {"$type": "string", "$ne": ""}},
            sort=[("total_edicoes", -1)],
        ) or db.livros.find_one({}, sort=[("total_edicoes", -1)])
        if destaque:
            exibir_destaque(destaque)

        mais_editados = list(
            db.livros.find().sort([("total_edicoes", -1), ("titulo", 1)]).limit(12)
        )
        exibir_fileira("Mais edições catalogadas", mais_editados)

        for assunto in categorias:
            livros_da_categoria = list(
                db.livros.find({"assuntos": assunto})
                .sort([("total_edicoes", -1), ("titulo", 1)])
                .limit(16)
            )
            exibir_fileira(assunto, livros_da_categoria)
    except PyMongoError as erro:
        st.error(f"Não foi possível montar o catálogo: {erro}")
        st.stop()

st.markdown(
    '<div class="rodape">Dados: Open Library. Capas armazenadas no GridFS.</div>',
    unsafe_allow_html=True,
)
