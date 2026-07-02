FROM python:3.7
RUN apt-get update -y && apt-get upgrade -y
RUN apt-get install \
    gcc nano \
    ffmpeg libasound-dev portaudio19-dev libportaudio2 libportaudiocpp0 \
    postgresql postgresql-contrib -y
RUN pip install numpy==1.21.6 scipy==1.7.3 matplotlib==3.5.3 pydub==0.25.1 pyaudio psycopg2-binary
WORKDIR /code