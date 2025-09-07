import requests
import time
import io
import wave
import threading
import queue
import numpy as np
import subprocess
import tempfile
import os
from concurrent.futures import ThreadPoolExecutor

class RealTimeTTSPlayer:
    """
    Real-time TTS streaming s okamžitým přehráváním
    """
    def __init__(self, server_url="http://localhost:5002"):
        self.server_url = server_url
        self.audio_queue = queue.Queue()
        self.playback_process = None
        self.is_playing = False
        self.chunk_counter = 0
        
    def split_text_smart(self, text, max_chars=80):
        """Inteligentní rozdělení textu pro plynulé mluvení"""
        # Rozdělení podle vět a větších celků
        import re
        
        # Nejprve podle teček, vykřičníků, otazníků
        sentences = re.split(r'[.!?]+', text)
        
        chunks = []
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
                
            # Pokud je věta krátká, přidáme celou
            if len(sentence) <= max_chars:
                chunks.append(sentence)
            else:
                # Rozdělíme podle čárek
                parts = sentence.split(',')
                current_chunk = ""
                
                for part in parts:
                    part = part.strip()
                    if len(current_chunk + ", " + part) <= max_chars:
                        if current_chunk:
                            current_chunk += ", " + part
                        else:
                            current_chunk = part
                    else:
                        if current_chunk:
                            chunks.append(current_chunk)
                        current_chunk = part
                        
                if current_chunk:
                    chunks.append(current_chunk)
        
        return [chunk for chunk in chunks if chunk.strip()]
    
    def generate_audio_chunk(self, text_chunk, chunk_id, language_id="cs", speaker_id="Ana Florence"):
        """Vygeneruje jeden audio chunk"""
        params = {
            "text": text_chunk,
            "language_id": language_id,
            "speaker_id": speaker_id,
        }
        
        try:
            start_time = time.time()
            response = requests.get(f"{self.server_url}/api/tts", params=params, timeout=30)
            generation_time = time.time() - start_time
            
            if response.status_code == 200:
                print(f"🎤 Chunk {chunk_id} vygenerován za {generation_time:.2f}s: {text_chunk[:50]}...")
                return {
                    'chunk_id': chunk_id,
                    'audio_data': response.content,
                    'text': text_chunk,
                    'generation_time': generation_time,
                    'ready_time': time.time()
                }
            else:
                print(f"❌ Chyba při generování chunk {chunk_id}: {response.status_code}")
                return None
                
        except Exception as e:
            print(f"❌ Chyba generování chunk {chunk_id}: {e}")
            return None
    
    def play_audio_data_aplay(self, audio_data):
        """Přehraje audio pomocí aplay (Linux)"""
        try:
            # Vytvoření dočasného souboru
            with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as temp_file:
                temp_file.write(audio_data)
                temp_filename = temp_file.name
            
            # Přehrání pomocí aplay
            process = subprocess.Popen(
                ['aplay', temp_filename],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            process.wait()
            
            # Smazání dočasného souboru
            os.unlink(temp_filename)
            
        except Exception as e:
            print(f"❌ Chyba přehrávání: {e}")
    
    def play_audio_data_sox(self, audio_data):
        """Přehraje audio pomocí sox (alternativa)"""
        try:
            process = subprocess.Popen(
                ['play', '-t', 'wav', '-'],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            process.communicate(input=audio_data)
            
        except Exception as e:
            print(f"❌ Chyba přehrávání sox: {e}")
    
    def play_audio_data_paplay(self, audio_data):
        """Přehraje audio pomocí paplay (PulseAudio)"""
        try:
            process = subprocess.Popen(
                ['paplay', '--format=s16le', '--rate=22050', '--channels=1'],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            
            # Extrakce raw audio dat z WAV
            audio_io = io.BytesIO(audio_data)
            with wave.open(audio_io, 'rb') as wav_file:
                raw_audio = wav_file.readframes(wav_file.getnframes())
            
            process.communicate(input=raw_audio)
            
        except Exception as e:
            print(f"❌ Chyba přehrávání paplay: {e}")
    
    def play_audio_chunk(self, chunk_data):
        """Přehraje audio chunk s fallback metodami"""
        audio_data = chunk_data['audio_data']
        
        # Zkusíme různé metody přehrávání
        playback_methods = [
            ('aplay', self.play_audio_data_aplay),
            ('paplay', self.play_audio_data_paplay), 
            ('sox', self.play_audio_data_sox)
        ]
        
        for method_name, method_func in playback_methods:
            try:
                method_func(audio_data)
                return True
            except:
                continue
        
        print(f"❌ Nepodařilo se přehrát chunk {chunk_data['chunk_id']}")
        return False
    
    def playback_worker(self):
        """Worker thread pro kontinuální přehrávání"""
        print("🔊 Spouštím playback worker...")
        first_chunk = True
        
        while True:
            try:
                chunk_data = self.audio_queue.get(timeout=30)  # 30s timeout
                
                if chunk_data is None:  # Konec streamingu
                    print("🏁 Konec přehrávání")
                    break
                
                if first_chunk:
                    print(f"🎵 Začínám přehrávání prvního chunku...")
                    first_chunk = False
                
                # Přehrání chunku
                chunk_id = chunk_data['chunk_id']
                text_preview = chunk_data['text'][:40]
                
                print(f"🔊 Přehrávám chunk {chunk_id}: {text_preview}...")
                start_play = time.time()
                
                success = self.play_audio_chunk(chunk_data)
                
                play_time = time.time() - start_play
                
                if success:
                    print(f"✅ Chunk {chunk_id} přehrán za {play_time:.2f}s")
                else:
                    print(f"❌ Chyba přehrávání chunk {chunk_id}")
                
                self.audio_queue.task_done()
                
            except queue.Empty:
                print("⏰ Timeout čekání na audio chunk")
                break
            except Exception as e:
                print(f"❌ Chyba v playback worker: {e}")
                break
    
    def stream_and_speak(self, text, language_id="cs", speaker_id="Ana Florence", max_workers=2):
        """
        Hlavní funkce - streamuje a mluví současně
        """
        print("="*60)
        print(f"🎤 REAL-TIME TTS STREAMING")
        print("="*60)
        print(f"Text: {text[:100]}{'...' if len(text) > 100 else ''}")
        print(f"Jazyk: {language_id}")
        print(f"Speaker: {speaker_id}")
        print("="*60)
        
        # Rozdělení textu
        chunks = self.split_text_smart(text, max_chars=60)
        print(f"📝 Text rozdělen na {len(chunks)} chunků")
        
        # Spuštění playback workeru
        playback_thread = threading.Thread(target=self.playback_worker, daemon=True)
        playback_thread.start()
        
        # Spuštění generování v thread pool
        start_time = time.time()
        first_chunk_time = None
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Odeslání úkolů
            future_to_chunk = {
                executor.submit(self.generate_audio_chunk, chunk_text, i+1, language_id, speaker_id): i+1
                for i, chunk_text in enumerate(chunks)
            }
            
            # Zpracování výsledků v pořadí dokončení
            completed_chunks = {}
            next_chunk_to_play = 1
            
            for future in future_to_chunk:
                try:
                    chunk_data = future.result()
                    if chunk_data:
                        chunk_id = chunk_data['chunk_id']
                        completed_chunks[chunk_id] = chunk_data
                        
                        if first_chunk_time is None:
                            first_chunk_time = time.time() - start_time
                            print(f"⚡ První chunk připraven za {first_chunk_time:.2f}s")
                        
                        # Přidáme chunky do fronty v pořadí
                        while next_chunk_to_play in completed_chunks:
                            self.audio_queue.put(completed_chunks[next_chunk_to_play])
                            del completed_chunks[next_chunk_to_play]
                            next_chunk_to_play += 1
                            
                except Exception as e:
                    print(f"❌ Chyba při zpracování future: {e}")
        
        # Signál konce generování
        self.audio_queue.put(None)
        
        # Čekání na dokončení přehrávání
        playback_thread.join(timeout=60)
        
        total_time = time.time() - start_time
        print("\n" + "="*60)
        print(f"🏁 STREAMING DOKONČEN")
        print(f"⏱️  Celkový čas: {total_time:.2f}s")
        print(f"⚡ Čas do prvního chunku: {first_chunk_time:.2f}s")
        print(f"📊 Rychlost: {len(chunks)} chunků za {total_time:.2f}s")
        print("="*60)


def test_audio_system():
    """Test audio systému"""
    print("🔧 Testování audio systému...")
    
    # Test aplay
    try:
        result = subprocess.run(['which', 'aplay'], capture_output=True)
        if result.returncode == 0:
            print("✅ aplay dostupný")
        else:
            print("❌ aplay není dostupný")
    except:
        print("❌ aplay test selhal")
    
    # Test paplay  
    try:
        result = subprocess.run(['which', 'paplay'], capture_output=True)
        if result.returncode == 0:
            print("✅ paplay dostupný")
        else:
            print("❌ paplay není dostupný")
    except:
        print("❌ paplay test selhal")
    
    # Test sox
    try:
        result = subprocess.run(['which', 'play'], capture_output=True)
        if result.returncode == 0:
            print("✅ sox play dostupný")
        else:
            print("❌ sox play není dostupný")
    except:
        print("❌ sox test selhal")


def main():
    """Test real-time TTS"""
    
    # Test audio systému
    test_audio_system()
    
    # Testovací text - rozumně dlouhý pro demonstraci streamingu
    test_text = """
    Dobrý den, vítejte v demonstraci real-time převodu textu na řeč. 
    Tato technologie umožňuje začít mluvit ještě před dokončením generování celého textu.
    Každá část je generována a okamžitě přehrána, což poskytuje plynulý zážitek.
    Systém pracuje s několika chunky současně a zajišťuje kontinuální přehrávání.
    Toto je ideální pro chatboty, asistenty a aplikace vyžadující rychlou odezvu.
    Děkuji za pozornost a doufám, že vám tato demonstrace ukázala možnosti streamingu.
    """
    
    try:
        # Test připojení k serveru
        response = requests.get("http://localhost:5002/", timeout=5)
        if response.status_code != 200:
            print("❌ TTS server není dostupný")
            return
            
        print("✅ TTS server je dostupný")
        
        # Vytvoření real-time playeru
        player = RealTimeTTSPlayer("http://localhost:5002")
        
        # Spuštění real-time streamingu
        player.stream_and_speak(
            text=test_text.strip(),
            language_id="cs",
            speaker_id="Ana Florence",
            max_workers=2  # Počet paralelních generátorů
        )
        
    except requests.exceptions.ConnectionError:
        print("❌ Nelze se připojit k TTS serveru na http://localhost:5002")
        print("💡 Ujistěte se, že TTS server běží v Dockeru")
    except KeyboardInterrupt:
        print("\n🛑 Přerušeno uživatelem")
    except Exception as e:
        print(f"❌ Chyba: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()
