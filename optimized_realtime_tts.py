import requests
import time
import threading
import queue
import subprocess
import tempfile
import os
from concurrent.futures import ThreadPoolExecutor
import json

class OptimizedRealTimeTTS:
    """
    Optimalizovaný real-time TTS s pokročilými funkcemi
    """
    def __init__(self, server_url="http://localhost:5002", cache_dir="tts_cache"):
        self.server_url = server_url
        self.cache_dir = cache_dir
        self.audio_queue = queue.Queue(maxsize=10)  # Limitovaná fronta
        self.generation_stats = {
            'total_chunks': 0,
            'generation_times': [],
            'playback_times': [],
            'first_chunk_time': None,
            'total_time': None
        }
        
        # Vytvoření cache adresáře
        os.makedirs(cache_dir, exist_ok=True)
        
    def get_cache_key(self, text, language_id, speaker_id):
        """Vytvoří cache klíč pro text"""
        import hashlib
        content = f"{text}_{language_id}_{speaker_id}"
        return hashlib.md5(content.encode()).hexdigest()
    
    def get_cached_audio(self, text, language_id, speaker_id):
        """Zkusí najít audio v cache"""
        cache_key = self.get_cache_key(text, language_id, speaker_id)
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.wav")
        
        if os.path.exists(cache_file):
            with open(cache_file, 'rb') as f:
                return f.read()
        return None
    
    def save_to_cache(self, text, language_id, speaker_id, audio_data):
        """Uloží audio do cache"""
        cache_key = self.get_cache_key(text, language_id, speaker_id)
        cache_file = os.path.join(self.cache_dir, f"{cache_key}.wav")
        
        with open(cache_file, 'wb') as f:
            f.write(audio_data)
    
    def smart_text_split(self, text, target_duration=3.0):
        """
        Inteligentní rozdělení textu podle odhadované délky audio
        ~150 znaků = ~3s audio při rychlosti 50 znaků/s
        """
        import re
        
        # Odhadovaná rychlost čtení (znaky za sekundu)
        chars_per_second = 15  # Pomalejší pro lepší srozumitelnost
        target_chars = int(target_duration * chars_per_second)
        
        # Rozdělení podle vět
        sentences = re.split(r'[.!?]+', text)
        chunks = []
        current_chunk = ""
        
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
                
            # Pokud přidání věty nepřekročí limit
            if len(current_chunk + " " + sentence) <= target_chars:
                if current_chunk:
                    current_chunk += " " + sentence
                else:
                    current_chunk = sentence
            else:
                # Uložit aktuální chunk a začít nový
                if current_chunk:
                    chunks.append(current_chunk)
                
                # Pokud je věta sama příliš dlouhá, rozdělit podle čárek
                if len(sentence) > target_chars:
                    parts = sentence.split(',')
                    temp_chunk = ""
                    for part in parts:
                        part = part.strip()
                        if len(temp_chunk + ", " + part) <= target_chars:
                            if temp_chunk:
                                temp_chunk += ", " + part
                            else:
                                temp_chunk = part
                        else:
                            if temp_chunk:
                                chunks.append(temp_chunk)
                            temp_chunk = part
                    current_chunk = temp_chunk
                else:
                    current_chunk = sentence
        
        if current_chunk:
            chunks.append(current_chunk)
            
        return [chunk.strip() for chunk in chunks if chunk.strip()]
    
    def generate_audio_optimized(self, text_chunk, chunk_id, language_id="cs", speaker_id="Ana Florence"):
        """Optimalizované generování s cache a lepším error handling"""
        
        # Zkusit cache
        cached_audio = self.get_cached_audio(text_chunk, language_id, speaker_id)
        if cached_audio:
            print(f"💾 Chunk {chunk_id} načten z cache: {text_chunk[:40]}...")
            return {
                'chunk_id': chunk_id,
                'audio_data': cached_audio,
                'text': text_chunk,
                'generation_time': 0.001,  # Cache hit
                'ready_time': time.time(),
                'from_cache': True
            }
        
        # Generování nového audio
        params = {
            "text": text_chunk,
            "language_id": language_id,
            "speaker_id": speaker_id,
        }
        
        max_retries = 2
        for attempt in range(max_retries):
            try:
                start_time = time.time()
                response = requests.get(
                    f"{self.server_url}/api/tts", 
                    params=params, 
                    timeout=20
                )
                generation_time = time.time() - start_time
                
                if response.status_code == 200:
                    # Uložit do cache
                    self.save_to_cache(text_chunk, language_id, speaker_id, response.content)
                    
                    print(f"🎤 Chunk {chunk_id} vygenerován za {generation_time:.2f}s: {text_chunk[:40]}...")
                    
                    return {
                        'chunk_id': chunk_id,
                        'audio_data': response.content,
                        'text': text_chunk,
                        'generation_time': generation_time,
                        'ready_time': time.time(),
                        'from_cache': False
                    }
                else:
                    print(f"❌ HTTP {response.status_code} pro chunk {chunk_id}, pokus {attempt+1}")
                    
            except requests.exceptions.Timeout:
                print(f"⏰ Timeout pro chunk {chunk_id}, pokus {attempt+1}")
            except Exception as e:
                print(f"❌ Chyba chunk {chunk_id}, pokus {attempt+1}: {e}")
                
            if attempt < max_retries - 1:
                time.sleep(1)  # Krátká pauza před dalším pokusem
        
        return None
    
    def play_audio_fast(self, audio_data):
        """Rychlé přehrání audio pomocí aplay"""
        try:
            process = subprocess.Popen(
                ['aplay', '-q'],  # -q pro tichý režim
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            process.communicate(input=audio_data)
            return process.returncode == 0
            
        except Exception:
            return False
    
    def playback_worker_optimized(self):
        """Optimalizovaný playback worker"""
        print("🔊 Playback worker připraven...")
        buffer_chunks = []
        
        while True:
            try:
                chunk_data = self.audio_queue.get(timeout=30)
                
                if chunk_data is None:
                    break
                
                chunk_id = chunk_data['chunk_id']
                start_play = time.time()
                
                success = self.play_audio_fast(chunk_data['audio_data'])
                
                playback_time = time.time() - start_play
                self.generation_stats['playback_times'].append(playback_time)
                
                if success:
                    cache_info = " (cache)" if chunk_data.get('from_cache') else ""
                    print(f"🔊 Chunk {chunk_id} přehrán{cache_info} - {playback_time:.2f}s")
                else:
                    print(f"❌ Chyba přehrávání chunk {chunk_id}")
                
                self.audio_queue.task_done()
                
            except queue.Empty:
                print("⏰ Playback timeout")
                break
            except Exception as e:
                print(f"❌ Playback error: {e}")
    
    def stream_with_stats(self, text, language_id="cs", speaker_id="Ana Florence", max_workers=3):
        """Streaming s detailními statistikami"""
        
        print("\n" + "="*70)
        print(f"🚀 OPTIMALIZOVANÝ REAL-TIME TTS")
        print("="*70)
        print(f"📝 Text: {text[:80]}{'...' if len(text) > 80 else ''}")
        print(f"🗣️  Speaker: {speaker_id} | Jazyk: {language_id}")
        print(f"⚙️  Workers: {max_workers} | Cache: {self.cache_dir}")
        
        # Rozdělení textu
        chunks = self.smart_text_split(text, target_duration=2.5)
        self.generation_stats['total_chunks'] = len(chunks)
        
        print(f"📊 Chunks: {len(chunks)} | Avg délka: {sum(len(c) for c in chunks)/len(chunks):.0f} znaků")
        print("="*70)
        
        # Spuštění playback workeru
        playback_thread = threading.Thread(target=self.playback_worker_optimized, daemon=True)
        playback_thread.start()
        
        start_time = time.time()
        
        # Paralelní generování
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_chunk = {
                executor.submit(self.generate_audio_optimized, chunk_text, i+1, language_id, speaker_id): i+1
                for i, chunk_text in enumerate(chunks)
            }
            
            completed_chunks = {}
            next_chunk = 1
            
            for future in future_to_chunk:
                try:
                    chunk_data = future.result()
                    if chunk_data:
                        chunk_id = chunk_data['chunk_id']
                        completed_chunks[chunk_id] = chunk_data
                        
                        # Statistiky
                        self.generation_stats['generation_times'].append(chunk_data['generation_time'])
                        
                        if self.generation_stats['first_chunk_time'] is None:
                            self.generation_stats['first_chunk_time'] = time.time() - start_time
                            print(f"⚡ První chunk za {self.generation_stats['first_chunk_time']:.2f}s")
                        
                        # Přidání do fronty v pořadí
                        while next_chunk in completed_chunks:
                            self.audio_queue.put(completed_chunks[next_chunk])
                            del completed_chunks[next_chunk]
                            next_chunk += 1
                            
                except Exception as e:
                    print(f"❌ Future error: {e}")
        
        # Ukončení
        self.audio_queue.put(None)
        playback_thread.join(timeout=60)
        
        total_time = time.time() - start_time
        self.generation_stats['total_time'] = total_time
        
        # Finální statistiky
        self.print_final_stats()
    
    def print_final_stats(self):
        """Vypíše detailní statistiky"""
        stats = self.generation_stats
        
        print("\n" + "="*70)
        print("📊 FINÁLNÍ STATISTIKY")
        print("="*70)
        
        print(f"⏱️  Celkový čas: {stats['total_time']:.2f}s")
        print(f"⚡ Čas do 1. chunku: {stats['first_chunk_time']:.2f}s")
        print(f"📦 Celkem chunks: {stats['total_chunks']}")
        
        if stats['generation_times']:
            avg_gen = sum(stats['generation_times']) / len(stats['generation_times'])
            min_gen = min(stats['generation_times'])
            max_gen = max(stats['generation_times'])
            print(f"🎤 Generování - Avg: {avg_gen:.2f}s | Min: {min_gen:.2f}s | Max: {max_gen:.2f}s")
        
        if stats['playback_times']:
            avg_play = sum(stats['playback_times']) / len(stats['playback_times'])
            total_audio = sum(stats['playback_times'])
            print(f"🔊 Přehrávání - Avg: {avg_play:.2f}s | Celkem audio: {total_audio:.2f}s")
        
        # Efektivita
        if stats['total_time'] and stats['playback_times']:
            efficiency = (sum(stats['playback_times']) / stats['total_time']) * 100
            print(f"📈 Efektivita: {efficiency:.1f}% (audio čas / celkový čas)")
        
        print("="*70)


def main():
    """Test optimalizovaného streamingu"""
    
    # Testovací text - různé délky vět
    test_text = """
    Ahoj! Jak se máte? Toto je test velmi rychlého real-time streamingu textu na řeč.
    Systém nyní používa inteligentní rozdělení textu podle odhadované délky audio.
    Každý chunk má optimální délku pro plynulé mluvení. Cache urychluje opakované použití.
    Paralelní zpracování zajišťuje minimální latenci. Statistiky ukazují výkonnost systému.
    Děkuji za testování této pokročilé implementace streamingu!
    """
    
    try:
        # Test serveru
        response = requests.get("http://localhost:5002/", timeout=5)
        if response.status_code != 200:
            print("❌ TTS server nedostupný")
            return
            
        print("✅ TTS server připraven")
        
        # Optimalizovaný streaming
        tts = OptimizedRealTimeTTS("http://localhost:5002", "tts_cache")
        
        # První run
        print("🔥 PRVNÍ SPUŠTĚNÍ (bez cache)")
        tts.stream_with_stats(
            text=test_text.strip(),
            language_id="cs", 
            speaker_id="Ana Florence",
            max_workers=3
        )
        
        # Druhý run - měl by být rychlejší díky cache
        print("\n\n🚀 DRUHÉ SPUŠTĚNÍ (s cache)")
        tts2 = OptimizedRealTimeTTS("http://localhost:5002", "tts_cache")
        tts2.stream_with_stats(
            text=test_text.strip(),
            language_id="cs",
            speaker_id="Ana Florence", 
            max_workers=3
        )
        
    except KeyboardInterrupt:
        print("\n🛑 Přerušeno")
    except Exception as e:
        print(f"❌ Chyba: {e}")


if __name__ == "__main__":
    main()
