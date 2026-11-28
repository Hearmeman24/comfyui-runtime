# Adding models

<!-- IF-LORA-MANAGER -->
## The easy way: the LoRA Manager page

Your pod has a page for adding LoRAs while it runs. On RunPod click
Connect, then open port 8190.

1. Paste a link and click Download. It takes CivitAI model pages, Hugging
   Face file links, and any link that ends in .safetensors, like the LoRAs
   from my LoRA Trainer.
2. If the CivitAI model has more than one version or file, the page asks
   which one you want.
3. When it says Ready, go back to ComfyUI and press R to refresh.

The My LoRAs tab shows every LoRA on your pod with its preview and trigger
words. Click the trigger words to copy them.

CivitAI downloads need your CivitAI token. Set it in the template before
you deploy, as shown below. If you forgot, the page lets you paste it for
this session only. Like your other ports, anyone with your pod URL can
open this page, so keep the URL private.

<!-- END-IF-LORA-MANAGER -->
## Download any CivitAI model straight into your pod

My templates can pull LoRAs and checkpoints from CivitAI for you at boot.
No downloading to your machine, no uploading to the pod.

Get your CivitAI token. You only do this once:

1. Click your profile picture, top right on CivitAI.
2. Click Account Settings, the cog icon.
3. Scroll all the way down to API Keys.
4. Click Add API Key, give it a name, and copy it somewhere safe.

Then every time you deploy:

1. Click Edit Template before you deploy, not after.
2. Expand the environment variables tab.
3. Paste your token into the civitai_token variable.
4. Add the model IDs you want to download: LoRAs in CIVITAI_LORAS,
   checkpoints in CIVITAI_CHECKPOINTS.

The model ID is the second part of the AIR on the model page. For more
than one, separate them with commas:

```
1081768,351306
```

Save and deploy. They download on their own. Your pod is already
running, so this is how you set it up for your next deploy. You can also
edit the same variables on this pod and restart it.

If the template you are deploying has no variable for model IDs, it
means I have not built it into that one yet. I have a lot of templates.
Tell me in the help-and-support channel on Discord and I will prioritise
it.

Full write-up:
https://civitai.red/articles/12333/how-to-use-hearmemans-civitai-downloader-when-deploying-a-runpod-template

## Add a LoRA from Hugging Face

<!-- IF-LORA-MANAGER -->
The LoRA Manager page above is the easiest way. Paste the link to the
.safetensors file there. If you prefer a terminal:

<!-- END-IF-LORA-MANAGER -->
1. On huggingface.co, open the page of the LoRA you want. Click "Files and
   versions". Right click the download arrow next to the .safetensors file
   and copy the link.
2. Open a terminal on your pod: on RunPod click Connect, open port 8888
   (JupyterLab), then click Terminal.
3. In the terminal, run these two commands. Replace the link with the one
   you copied:

```
cd /workspace/ComfyUI/models/loras
wget "https://huggingface.co/username/my-lora/resolve/main/my-lora.safetensors"
```

4. When the download finishes, go back to ComfyUI and press R to refresh.
   Your LoRA now shows up in the LoRA loader's list.
