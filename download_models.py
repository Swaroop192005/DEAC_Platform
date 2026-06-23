import os
from huggingface_hub import hf_hub_download

def download_models():
    # Create models directory
    models_dir = "./models"
    os.makedirs(models_dir, exist_ok=True)
    
    # 1. Download Gemma 3:4b
    print("Downloading Gemma 3 4B Instruct GGUF from Hugging Face...")
    gemma_path = hf_hub_download(
        repo_id="bartowski/google_gemma-3-4b-it-GGUF",
        filename="google_gemma-3-4b-it-Q4_K_M.gguf",
        local_dir=models_dir
    )
    print(f"Gemma 3:4b downloaded to: {gemma_path}")
    
    # 2. Download Qwen 3:14b
    # print("\nDownloading Qwen 3 14B GGUF from Hugging Face...")
    # qwen_path = hf_hub_download(
    #     repo_id="bartowski/Qwen_Qwen3-14B-GGUF",
    #     filename="Qwen_Qwen3-14B-Q4_K_M.gguf",
    #     local_dir=models_dir
    # )
    # print(f"Qwen 3:14b downloaded to: {qwen_path}")

if __name__ == "__main__":
    download_models()
