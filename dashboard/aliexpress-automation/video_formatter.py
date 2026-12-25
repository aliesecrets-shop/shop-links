import os
from moviepy.editor import VideoFileClip, ColorClip, CompositeVideoClip

def format_for_shorts(input_path: str, output_path: str) -> bool:
    print(f"Converting {input_path} into 9:16 Vertical format for Shorts...")
    try:
        clip = VideoFileClip(input_path)
        
        # Target dimensions (1080x1920 is standard 9:16)
        target_w, target_h = 1080, 1920
        
        # Check if already vertical enough
        if clip.w / clip.h < 0.65:
            print("Video is already vertical. Simply copying.")
            clip.write_videofile(output_path, codec="libx264", audio_codec="aac", logger=None)
            return True
            
        # Resize to width 1080, maintaining aspect ratio
        clip_resized = clip.resize(width=target_w)
        
        # Create a black background
        background = ColorClip(size=(target_w, target_h), color=(0, 0, 0), duration=clip.duration)
        
        # Composite video centered on the black background
        final = CompositeVideoClip([background, clip_resized.set_position("center")])
        
        # YouTube Shorts must be under 60 seconds
        if final.duration > 59.5:
            print("Video is longer than 60s, trimming to 59s...")
            final = final.subclip(0, 59.5)
            
        final.write_videofile(output_path, fps=30, codec="libx264", audio_codec="aac", logger=None)
        
        clip.close()
        background.close()
        final.close()
        print("Successfully converted to vertical format!")
        return True
        
    except Exception as e:
        print(f"Error during video conversion: {e}")
        return False

if __name__ == "__main__":
    format_for_shorts("temp_images/test_video.mp4", "temp_images/test_video_shorts.mp4")
